"""Command-line entry point for the Monday CRM connector.

Usage:
    python -m monday_crm.cli sync --input task_output.json
    python -m monday_crm.cli sync --input task_output.json --dry-run
    python -m monday_crm.cli ping

The scheduled Claude task should write its results to a JSON file following the
contract in examples/task_output.example.json, then call ``sync``.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from .client import MondayAPIError, MondayClient
from .config import ConfigError, load_config
from .connector import CRMConnector


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="monday_crm", description=__doc__)
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Enable debug logging."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sync = sub.add_parser("sync", help="Sync a task-output file to monday.com.")
    sync.add_argument(
        "--input", "-i", required=True, help="Path to the task-output JSON file."
    )
    sync.add_argument(
        "--dry-run", action="store_true",
        help="Resolve and log planned changes without writing to monday.com.",
    )

    sub.add_parser("ping", help="Verify credentials by querying the board name.")
    return parser


def _cmd_ping() -> int:
    config = load_config()
    client = MondayClient(config)
    data = client.execute(
        "query ($b: ID!) { boards(ids: [$b]) { id name } }",
        {"b": str(config.board_id)},
    )
    boards = data.get("boards") or []
    if not boards:
        print(f"No board found with id {config.board_id}.", file=sys.stderr)
        return 1
    print(f"OK - connected to board {boards[0]['name']!r} (id {boards[0]['id']}).")
    return 0


def _cmd_sync(input_path: str, dry_run: bool) -> int:
    config = load_config(dry_run=dry_run)
    connector = CRMConnector(MondayClient(config), config)
    result = connector.sync_file(input_path)

    print(json.dumps({
        "dry_run": dry_run,
        "summary": result.as_summary(),
        "items": [vars(i) for i in result.items],
    }, indent=2))
    return 1 if result.failed else 0


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    try:
        if args.command == "ping":
            return _cmd_ping()
        if args.command == "sync":
            return _cmd_sync(args.input, args.dry_run)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    except MondayAPIError as exc:
        print(f"monday.com API error: {exc}", file=sys.stderr)
        return 3
    except FileNotFoundError as exc:
        print(f"Input file not found: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
