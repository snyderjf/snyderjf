# Scheduled prompt — Tuesday CRM sync

Paste this as the prompt for a **Tuesday-morning Claude Code web scheduled
session** (see README → "Scheduling on Tuesday mornings"). It runs your weekly
task, writes the result to a contract file, and pushes it to monday.com.

---

You are running the weekly CRM update. Do the following in order:

1. **Gather this week's CRM updates.** <!-- Replace this step with your real
   task: summarize the week's deals, read a report, query a source, etc. -->
   Produce, for each account that changed, its name, the column updates, and a
   short note for the activity feed.

2. **Write the results to `task_output.json`** at the repo root, following the
   contract in `examples/task_output.example.json` exactly:
   - `items[].name` — account name (used to match the existing item).
   - `items[].columns` — monday.com **column IDs** mapped to values. Scalars are
     fine for text/number columns; use objects for status/date/email (e.g.
     `{"label": "Done"}`, `{"date": "2026-06-02"}`).
   - `items[].update` — optional note posted to the item's activity feed.
   - `items[].item_id` — optional; set it to update a specific item and skip the
     name lookup.
   - top-level `summary` + `summary_item_name` — optional weekly summary posted
     as an update on a named item.

3. **Validate without writing** to catch problems first:
   ```bash
   python -m monday_crm.cli sync --input task_output.json --dry-run
   ```

4. **Push the updates to monday.com:**
   ```bash
   python -m monday_crm.cli sync --input task_output.json
   ```

5. **Report** the JSON summary the CLI printed (created/updated/skipped/failed).
   If any item failed, include the error message for that item.

Do not invent column IDs — use only the IDs configured for the board. If you are
unsure of a column ID, run `python -m monday_crm.cli ping` to confirm
connectivity and ask the user for the column mapping rather than guessing.
