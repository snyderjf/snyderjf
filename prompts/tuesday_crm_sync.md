# Scheduled prompt — Tuesday NJ attorney BD outreach → CRM

Paste this as the prompt for a **Tuesday-morning Claude Code web scheduled
session** (see README → "Scheduling on Tuesday mornings"). It runs the
**"NJ attorney BD outreach"** task, writes the result to a contract file, and
pushes it to monday.com.

---

You are running the weekly **NJ attorney business-development outreach** update.
Do the following in order:

1. **Run the NJ attorney BD outreach task** and collect its structured output —
   one record per attorney that was contacted, replied, or newly added this
   week.

2. **Write the results to `task_output.json`** at the repo root, following the
   contract in `examples/task_output.example.json`. Each attorney is one item:
   - `items[].name` — the attorney's full name (used to match the existing
     CRM item, so keep the spelling consistent week to week).
   - `items[].columns` — use the **friendly field names** below; they are
     translated to monday.com column IDs via the configured column map, so you
     do **not** need to know the raw column IDs:
     - `firm` — law firm name
     - `practice_area` — status/label, e.g. `{ "label": "Employment" }`
     - `email` — `{ "email": "x@firm.com", "text": "Display Name" }`
     - `phone` — string
     - `city` — string (e.g. "Newark, NJ")
     - `status` — outreach stage label, e.g. `{ "label": "Contacted" }`,
       `{ "label": "Replied" }`, `{ "label": "Meeting booked" }`,
       `{ "label": "New Lead" }`
     - `last_contact` — `{ "date": "2026-06-02" }`
     - `source` — where the lead came from
   - `items[].update` — a short note for the attorney's activity feed (what you
     sent, the reply, next step).
   - `items[].item_id` — optional; set it to update a specific known item and
     skip the name lookup.
   - top-level `summary` + `summary_item_name` — a one-line weekly recap posted
     as an update on a named item (e.g. "Weekly Summary").

3. **Validate without writing** to catch problems first:
   ```bash
   python -m monday_crm.cli sync --input task_output.json --dry-run
   ```

4. **Push the updates to monday.com:**
   ```bash
   python -m monday_crm.cli sync --input task_output.json
   ```

5. **Report** the JSON summary the CLI printed (created/updated/skipped/failed).
   If any attorney failed, include that item's error message.

Use only the friendly field names listed above (or column IDs you've confirmed).
If a field isn't in the column map and you're unsure of its column ID, leave it
out and flag it rather than guessing. Run `python -m monday_crm.cli ping` first
if you need to confirm connectivity to the board.
