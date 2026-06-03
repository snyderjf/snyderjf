"""Configuration loading for the Monday CRM connector.

Configuration is read from environment variables so the same code runs locally,
in CI, and inside a scheduled Claude Code session without code changes.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

# monday.com pins breaking changes behind a dated API version. Keep this in one
# place so upgrading the API contract is a one-line change.
DEFAULT_API_VERSION = "2024-10"
DEFAULT_ENDPOINT = "https://api.monday.com/v2"


class ConfigError(RuntimeError):
    """Raised when required configuration is missing or invalid."""


@dataclass(frozen=True)
class Config:
    """Runtime configuration for the connector.

    Attributes:
        api_token: monday.com personal/API token (Authorization header).
        board_id: Numeric id of the CRM board to write to.
        endpoint: GraphQL endpoint (override for monday.com EU/self-hosted).
        api_version: Dated monday.com API version header.
        default_group_id: Group new items land in when none is specified.
        match_case_insensitive: Match existing items by name ignoring case.
        column_map: Friendly field name -> monday.com column ID. Lets the task
            emit human-readable keys (e.g. "firm") that are translated to the
            board's column IDs (e.g. "text8") at sync time.
        dry_run: When true, resolve/plan changes but send no mutations.
    """

    api_token: str
    board_id: int
    endpoint: str = DEFAULT_ENDPOINT
    api_version: str = DEFAULT_API_VERSION
    default_group_id: str | None = None
    match_case_insensitive: bool = True
    column_map: dict[str, str] = field(default_factory=dict)
    dry_run: bool = False


def _require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(
            f"Missing required environment variable {name!r}. "
            "See .env.example for the full list."
        )
    return value


def _load_column_map() -> dict[str, str]:
    """Load the friendly-name -> column-ID map.

    ``MONDAY_COLUMN_MAP`` holds inline JSON; ``MONDAY_COLUMN_MAP_FILE`` points to
    a JSON file. Inline takes precedence. Missing/empty is fine (no mapping).
    """
    inline = os.environ.get("MONDAY_COLUMN_MAP", "").strip()
    path = os.environ.get("MONDAY_COLUMN_MAP_FILE", "").strip()
    raw: str | None = None
    if inline:
        raw = inline
    elif path:
        try:
            raw = Path(path).read_text(encoding="utf-8")
        except OSError as exc:
            raise ConfigError(f"Cannot read MONDAY_COLUMN_MAP_FILE {path!r}: {exc}") from exc
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"MONDAY_COLUMN_MAP is not valid JSON: {exc}") from exc
    if not isinstance(parsed, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()
    ):
        raise ConfigError("MONDAY_COLUMN_MAP must be a JSON object of string->string.")
    return parsed


def load_config(*, dry_run: bool = False) -> Config:
    """Build a :class:`Config` from the process environment.

    Required: ``MONDAY_API_TOKEN``, ``MONDAY_BOARD_ID``.
    Optional: ``MONDAY_API_ENDPOINT``, ``MONDAY_API_VERSION``,
    ``MONDAY_DEFAULT_GROUP_ID``, ``MONDAY_MATCH_CASE_INSENSITIVE``.
    """
    board_raw = _require("MONDAY_BOARD_ID")
    try:
        board_id = int(board_raw)
    except ValueError as exc:
        raise ConfigError(
            f"MONDAY_BOARD_ID must be an integer, got {board_raw!r}"
        ) from exc

    case_insensitive = os.environ.get(
        "MONDAY_MATCH_CASE_INSENSITIVE", "true"
    ).strip().lower() not in ("0", "false", "no")

    return Config(
        api_token=_require("MONDAY_API_TOKEN"),
        board_id=board_id,
        endpoint=os.environ.get("MONDAY_API_ENDPOINT", DEFAULT_ENDPOINT).strip()
        or DEFAULT_ENDPOINT,
        api_version=os.environ.get("MONDAY_API_VERSION", DEFAULT_API_VERSION).strip()
        or DEFAULT_API_VERSION,
        default_group_id=(os.environ.get("MONDAY_DEFAULT_GROUP_ID") or "").strip()
        or None,
        match_case_insensitive=case_insensitive,
        column_map=_load_column_map(),
        dry_run=dry_run,
    )
