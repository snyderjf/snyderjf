"""Configuration loading for the Monday CRM connector.

Configuration is read from environment variables so the same code runs locally,
in CI, and inside a scheduled Claude Code session without code changes.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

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
        dry_run: When true, resolve/plan changes but send no mutations.
    """

    api_token: str
    board_id: int
    endpoint: str = DEFAULT_ENDPOINT
    api_version: str = DEFAULT_API_VERSION
    default_group_id: str | None = None
    match_case_insensitive: bool = True
    dry_run: bool = False


def _require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(
            f"Missing required environment variable {name!r}. "
            "See .env.example for the full list."
        )
    return value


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
        dry_run=dry_run,
    )
