"""High-level sync engine: turn a Claude task's output into monday.com writes.

The scheduled Claude task is responsible for producing a JSON document that
follows the contract documented in ``examples/task_output.example.json``. This
module reads that contract and reconciles it against the board: creating or
updating items, setting column values, and posting per-item update notes.

Reconciliation is idempotent on item *name* by default, so re-running the same
output (e.g. a retried scheduled session) does not create duplicates.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .client import MondayClient
from .config import Config

logger = logging.getLogger(__name__)


@dataclass
class ItemResult:
    name: str
    item_id: int | None
    action: str  # "created" | "updated" | "skipped" | "failed"
    posted_update: bool = False
    error: str | None = None


@dataclass
class SyncResult:
    created: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0
    items: list[ItemResult] = field(default_factory=list)

    def record(self, result: ItemResult) -> None:
        self.items.append(result)
        setattr(self, result.action, getattr(self, result.action, 0) + 1)

    def as_summary(self) -> str:
        return (
            f"created={self.created} updated={self.updated} "
            f"skipped={self.skipped} failed={self.failed}"
        )


def _coerce_column_values(columns: dict[str, Any]) -> dict[str, Any]:
    """Normalize friendly Python values into monday.com column payloads.

    Scalars are passed through (numbers are stringified, as monday expects),
    while dict values (status/date/email objects) are sent verbatim.
    """
    coerced: dict[str, Any] = {}
    for column_id, value in columns.items():
        if isinstance(value, bool):
            # Booleans map to checkbox columns.
            coerced[column_id] = {"checked": "true" if value else "false"}
        elif isinstance(value, (int, float)):
            coerced[column_id] = str(value)
        else:
            coerced[column_id] = value
    return coerced


class CRMConnector:
    """Reconcile a task-output contract against a monday.com CRM board."""

    def __init__(self, client: MondayClient, config: Config):
        self._client = client
        self._config = config
        self._name_index: dict[str, int] | None = None

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def sync_file(self, path: str | Path) -> SyncResult:
        """Load a task-output JSON file and sync it to the board."""
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return self.sync(data)

    def sync(self, data: dict[str, Any]) -> SyncResult:
        """Sync an in-memory task-output contract to the board."""
        items = data.get("items") or []
        if not isinstance(items, list):
            raise ValueError("'items' must be a list")

        result = SyncResult()
        for raw in items:
            result.record(self._sync_item(raw))

        # Optional board-level summary, posted as an update on a chosen item.
        summary = data.get("summary")
        summary_item = data.get("summary_item_name")
        if summary and summary_item:
            self._post_summary(summary_item, summary)

        logger.info("Sync complete: %s", result.as_summary())
        return result

    # ------------------------------------------------------------------ #
    # Item reconciliation
    # ------------------------------------------------------------------ #
    def _sync_item(self, raw: dict[str, Any]) -> ItemResult:
        name = (raw.get("name") or "").strip()
        if not name:
            return ItemResult(name="", item_id=None, action="failed",
                              error="item is missing required 'name'")

        columns = _coerce_column_values(self._map_columns(raw.get("columns") or {}))
        group_id = raw.get("group") or self._config.default_group_id
        update_body = raw.get("update")

        try:
            item_id = raw.get("item_id") or self._find_item_id(name)
            if item_id:
                action = self._update_item(int(item_id), columns)
            else:
                item_id = self._create_item(name, group_id, columns)
                action = "created"

            posted = False
            if update_body:
                posted = self._post_update(int(item_id), str(update_body))

            return ItemResult(name=name, item_id=int(item_id), action=action,
                              posted_update=posted)
        except Exception as exc:  # noqa: BLE001 - surface per-item, keep going
            logger.exception("Failed to sync item %r", name)
            return ItemResult(name=name, item_id=None, action="failed", error=str(exc))

    def _map_columns(self, columns: dict[str, Any]) -> dict[str, Any]:
        """Translate friendly field names to monday.com column IDs.

        Keys present in ``config.column_map`` are translated; unknown keys are
        passed through unchanged (assumed to already be column IDs).
        """
        column_map = self._config.column_map
        if not column_map:
            return columns
        return {column_map.get(key, key): value for key, value in columns.items()}

    def _update_item(self, item_id: int, columns: dict[str, Any]) -> str:
        if not columns:
            return "skipped"
        if self._config.dry_run:
            logger.info("[dry-run] would update item %s with %s", item_id, columns)
            return "updated"
        mutation = """
        mutation ($board: ID!, $item: ID!, $vals: JSON!) {
          change_multiple_column_values(board_id: $board, item_id: $item,
                                         column_values: $vals) { id }
        }
        """
        self._client.execute(mutation, {
            "board": str(self._config.board_id),
            "item": str(item_id),
            "vals": json.dumps(columns),
        })
        return "updated"

    def _create_item(
        self, name: str, group_id: str | None, columns: dict[str, Any]
    ) -> int:
        if self._config.dry_run:
            logger.info("[dry-run] would create item %r in group %s", name, group_id)
            # Cache a fake id so a later update in the same run is consistent.
            fake_id = -(len(self._ensure_index()) + 1)
            self._ensure_index()[self._key(name)] = fake_id
            return fake_id
        mutation = """
        mutation ($board: ID!, $group: String, $name: String!, $vals: JSON) {
          create_item(board_id: $board, group_id: $group, item_name: $name,
                      column_values: $vals, create_labels_if_missing: true) { id }
        }
        """
        data = self._client.execute(mutation, {
            "board": str(self._config.board_id),
            "group": group_id,
            "name": name,
            "vals": json.dumps(columns) if columns else None,
        })
        item_id = int(data["create_item"]["id"])
        self._ensure_index()[self._key(name)] = item_id
        return item_id

    def _post_update(self, item_id: int, body: str) -> bool:
        if self._config.dry_run:
            logger.info("[dry-run] would post update on item %s", item_id)
            return True
        mutation = """
        mutation ($item: ID!, $body: String!) {
          create_update(item_id: $item, body: $body) { id }
        }
        """
        self._client.execute(mutation, {"item": str(item_id), "body": body})
        return True

    def _post_summary(self, item_name: str, summary: str) -> None:
        item_id = self._find_item_id(item_name)
        if not item_id:
            logger.warning(
                "summary_item_name %r not found on board; skipping summary update",
                item_name,
            )
            return
        self._post_update(int(item_id), summary)

    # ------------------------------------------------------------------ #
    # Name -> id resolution (cached, paginated)
    # ------------------------------------------------------------------ #
    def _key(self, name: str) -> str:
        return name.lower() if self._config.match_case_insensitive else name

    def _find_item_id(self, name: str) -> int | None:
        return self._ensure_index().get(self._key(name))

    def _ensure_index(self) -> dict[str, int]:
        if self._name_index is None:
            self._name_index = self._build_index()
        return self._name_index

    def _build_index(self) -> dict[str, int]:
        """Page through the board once and index existing items by name."""
        index: dict[str, int] = {}
        cursor: str | None = None
        query = """
        query ($board: ID!, $cursor: String) {
          boards(ids: [$board]) {
            items_page(limit: 100, cursor: $cursor) {
              cursor
              items { id name }
            }
          }
        }
        """
        while True:
            data = self._client.execute(query, {
                "board": str(self._config.board_id),
                "cursor": cursor,
            })
            boards = data.get("boards") or []
            if not boards:
                break
            page = boards[0].get("items_page") or {}
            for item in page.get("items") or []:
                # First occurrence wins so we update the original, not a dupe.
                index.setdefault(self._key(item["name"]), int(item["id"]))
            cursor = page.get("cursor")
            if not cursor:
                break
        logger.info("Indexed %d existing items from board %s", len(index),
                    self._config.board_id)
        return index
