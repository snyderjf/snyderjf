# Monday CRM Connector

Push the output of a **scheduled Claude task** straight into a
[monday.com](https://monday.com) CRM board. Built for the workflow: *every
Tuesday morning, Claude runs my weekly task and then updates the CRM.*

```
Tuesday-morning scheduled Claude session
        │  runs your weekly task
        ▼
   task_output.json   ◄── contract: examples/task_output.example.json
        │  python -m monday_crm.cli sync --input task_output.json
        ▼
   monday.com board   ◄── items created/updated + activity-feed notes
```

The connector is plain Python over monday.com's GraphQL API v2 — one dependency
(`requests`), no SDK lock-in.

## What it does

- **Upserts items by name** — re-running the same output won't create
  duplicates (idempotent). Pass an explicit `item_id` to target a specific item.
- **Sets column values** — text, numbers, status, date, email, checkbox, etc.
- **Posts activity-feed notes** — per-item `update`, plus an optional weekly
  `summary` on a named item.
- **Survives monday.com quirks** — treats HTTP-200-with-errors as failures and
  retries rate-limit / complexity errors with backoff.
- **`--dry-run`** — resolves and logs the plan without writing anything.

## Setup

1. **Install** (Python 3.10+):
   ```bash
   pip install -r requirements.txt
   ```
2. **Configure** — copy `.env.example` and fill in your values, or set these in
   your Claude Code web environment:
   - `MONDAY_API_TOKEN` — monday.com → *Avatar → Developers → My Access Tokens*.
   - `MONDAY_BOARD_ID` — the number in your board URL `/boards/<BOARD_ID>`.
   - Optional: `MONDAY_DEFAULT_GROUP_ID`, `MONDAY_MATCH_CASE_INSENSITIVE`,
     `MONDAY_API_ENDPOINT`, `MONDAY_API_VERSION`.
3. **Verify connectivity:**
   ```bash
   python -m monday_crm.cli ping
   # OK - connected to board 'Sales CRM' (id 1234567890).
   ```

## The task-output contract

Your scheduled task writes a JSON file describing the changes. Full example in
[`examples/task_output.example.json`](examples/task_output.example.json):

```json
{
  "summary": "Weekly CRM update. 2 deals advanced, 1 new lead.",
  "summary_item_name": "Weekly Summary",
  "items": [
    {
      "name": "Acme Corp",
      "group": "topics",
      "columns": {
        "status": { "label": "Working on it" },
        "deal_value": 25000,
        "last_contact": { "date": "2026-06-02" }
      },
      "update": "Call went well. Revised proposal Wednesday."
    }
  ]
}
```

| Field | Required | Notes |
|-------|----------|-------|
| `items[].name` | ✅ | Account name; used to match an existing item. |
| `items[].columns` | — | Keyed by monday.com **column ID**. Scalars for text/number; objects for status/date/email. Numbers are stringified automatically. |
| `items[].update` | — | Note posted to the item's activity feed. |
| `items[].item_id` | — | Target a specific item and skip name lookup. |
| `items[].group` | — | Group for newly created items (falls back to `MONDAY_DEFAULT_GROUP_ID`). |
| `summary` + `summary_item_name` | — | Weekly summary posted as an update on a named item. |

> **Column IDs, not titles.** monday.com identifies columns by ID (e.g.
> `status`, `numbers8`, `date4`), not by their display title. Run
> `python -m monday_crm.cli ping` to confirm the board, and grab IDs from the
> board's column settings.

## Usage

```bash
# Preview without writing
python -m monday_crm.cli sync --input task_output.json --dry-run

# Apply to monday.com
python -m monday_crm.cli sync --input task_output.json
```

The CLI prints a JSON report and exits non-zero if any item failed:

```json
{
  "dry_run": false,
  "summary": "created=1 updated=2 skipped=0 failed=0",
  "items": [ { "name": "Acme Corp", "item_id": 123, "action": "updated", "posted_update": true } ]
}
```

Exit codes: `0` success · `1` one or more items failed · `2` config/input error
· `3` monday.com API error.

## Scheduling on Tuesday mornings

This is wired for a **Claude Code web scheduled session** (no separate server).

1. Push this repo to GitHub.
2. In Claude Code on the web, create an environment for the repo and add
   `MONDAY_API_TOKEN` and `MONDAY_BOARD_ID` as environment variables/secrets.
3. Create a **scheduled trigger** set to Tuesday morning (e.g. 08:00 in your
   timezone) and use the prompt in
   [`prompts/tuesday_crm_sync.md`](prompts/tuesday_crm_sync.md). That prompt
   tells the session to run your weekly task, write `task_output.json`, dry-run,
   then sync.

See the Claude Code on the web docs for triggers/scheduling:
<https://code.claude.com/docs/en/claude-code-on-the-web>.

### Optional: auto-install deps each session

A ready-to-use SessionStart hook lives at `.claude/setup.sh` (it runs
`pip install -r requirements.txt`). Enabling it modifies agent startup config,
so it's left opt-in — add this to `.claude/settings.json` yourself if you want
it:

```json
{
  "hooks": {
    "SessionStart": [
      { "hooks": [ { "type": "command", "command": "bash .claude/setup.sh" } ] }
    ]
  }
}
```

## Development

```bash
pip install -r requirements.txt pytest
pytest            # runs the offline test suite (no network/credentials needed)
```

The tests use a fake transport, so they run without monday.com credentials.

## Project layout

```
monday_crm/
  config.py      # env-driven configuration
  client.py      # GraphQL transport: error envelope + retry/backoff
  connector.py   # sync engine: upsert items, set columns, post updates
  cli.py         # `sync` and `ping` commands
prompts/
  tuesday_crm_sync.md      # prompt for the scheduled session
examples/
  task_output.example.json # the contract your task should emit
.claude/
  setup.sh                 # optional SessionStart dependency installer
```
