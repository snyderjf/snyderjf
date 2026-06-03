# Monday CRM Connector

Push the output of a **scheduled Claude task** straight into a
[monday.com](https://monday.com) CRM board. Built for the workflow: *every
Tuesday morning, Claude runs the **"NJ attorney BD outreach"** task and then
updates the CRM* — one item per attorney, with outreach status and activity
notes. The contract is generic, so it works for any structured task output.

```
Tuesday-morning scheduled Claude session
        │  runs the NJ attorney BD outreach task
        ▼
   task_output.json   ◄── contract: examples/task_output.example.json
        │  python -m monday_crm.cli sync --input task_output.json
        ▼
   monday.com board   ◄── attorneys created/updated + activity-feed notes
```

The connector is plain Python over monday.com's GraphQL API v2 — one dependency
(`requests`), no SDK lock-in.

## What it does

- **Upserts attorneys by name** — re-running the same output won't create
  duplicates (idempotent). Pass an explicit `item_id` to target a specific item.
- **Friendly field names** — your task emits `firm`, `practice_area`, `status`,
  `email`… and a configurable column map translates them to monday.com column
  IDs, so board internals stay out of every task run.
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
   - `MONDAY_COLUMN_MAP_FILE` (or inline `MONDAY_COLUMN_MAP`) — see
     [Column mapping](#column-mapping) below.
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
  "summary": "NJ attorney BD outreach — 3 contacted, 1 reply, 1 meeting booked.",
  "summary_item_name": "Weekly Summary",
  "items": [
    {
      "name": "Jane R. Calabrese",
      "group": "topics",
      "columns": {
        "firm": "Calabrese & Wood LLP",
        "practice_area": { "label": "Commercial Litigation" },
        "email": { "email": "jcalabrese@example.com", "text": "Jane Calabrese" },
        "status": { "label": "Contacted" },
        "last_contact": { "date": "2026-06-02" }
      },
      "update": "Sent intro email re: co-counsel referrals. Follow up Thursday."
    }
  ]
}
```

| Field | Required | Notes |
|-------|----------|-------|
| `items[].name` | ✅ | Attorney's full name; used to match an existing item. |
| `items[].columns` | — | Friendly field names (via the column map) **or** raw monday.com column IDs. Scalars for text/number; objects for status/date/email. Numbers are stringified automatically. |
| `items[].update` | — | Note posted to the item's activity feed. |
| `items[].item_id` | — | Target a specific item and skip name lookup. |
| `items[].group` | — | Group for newly created items (falls back to `MONDAY_DEFAULT_GROUP_ID`). |
| `summary` + `summary_item_name` | — | Weekly summary posted as an update on a named item. |

### Column mapping

monday.com identifies columns by **ID** (e.g. `status1`, `date4`), not display
title. Rather than bake those IDs into every task run, map friendly names once:

```json
// examples/column_map.example.json — point MONDAY_COLUMN_MAP_FILE at this
{
  "firm": "text",
  "practice_area": "status",
  "email": "email",
  "status": "status1",
  "last_contact": "date"
}
```

The task emits `firm`, `status`, … and the connector translates them to the IDs
above. Keys not in the map pass through unchanged, so you can also emit raw
column IDs directly. Find your board's column IDs in the column menu
(*Settings → "Column ID"*), and run `python -m monday_crm.cli ping` to confirm
you're pointed at the right board.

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
   Also set `MONDAY_COLUMN_MAP_FILE=examples/column_map.example.json` (after
   editing it with your real column IDs), or inline `MONDAY_COLUMN_MAP`.
3. Create a **scheduled trigger** set to Tuesday morning (e.g. 08:00 in your
   timezone) and use the prompt in
   [`prompts/tuesday_crm_sync.md`](prompts/tuesday_crm_sync.md). That prompt
   tells the session to run the **NJ attorney BD outreach** task, write
   `task_output.json`, dry-run, then sync.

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
  config.py      # env-driven configuration + column map loader
  client.py      # GraphQL transport: error envelope + retry/backoff
  connector.py   # sync engine: upsert items, map+set columns, post updates
  cli.py         # `sync` and `ping` commands
prompts/
  tuesday_crm_sync.md       # prompt for the NJ attorney BD scheduled session
examples/
  task_output.example.json  # the contract your task should emit
  column_map.example.json   # friendly field name -> monday column ID map
.claude/
  setup.sh                  # optional SessionStart dependency installer
```
