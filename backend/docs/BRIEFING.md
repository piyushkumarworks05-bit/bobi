# Business briefing

Upload a table, confirm what its columns mean, get a plain-language account of what changed.

## Flow
1. Import and review the file as usual (approve the cleaned version).
2. `GET /api/analysis/projects/{project}/briefing/setup` suggests the date, amount and breakdown columns.
3. `POST .../briefing/confirm` with your choices. The date format (day-first, month-first or ISO)
   must be stated; the engine does not guess it.
4. `POST .../briefing/run`, then `GET .../briefing`, `.../briefing/report.html`, `.../briefing/report.pdf`.

## How it stays honest
- Only complete periods are compared (at least 90% of the period present).
- Numbers are exact decimals and re-computed through DuckDB; mismatch = BLOCKED, no findings shown.
- A column that is at least 95% readable is used; unreadable rows are counted and left out.
- Price / volume effects add up exactly to the change.
- Sentences are templates, checked so no number appears that is not in the facts.
- Options are "to consider", never instructions, and carry the evidence behind them.

## Linking a second table
If the project has another table (for example customers) with a unique key that matches a column in
the main table, the setup offers its columns under "Other tables". You confirm the link; rows with no
match are shown as "(no match)" only if you accept them. It is a lookup: the main table's rows are
never added, dropped or repeated. A non-unique key is refused. The lookup is re-done as a database
join and compared value by value; a difference blocks the briefing.

## Deeper analysis
- **Trend / forecast** needs 4+ complete periods and a steady line; it is an estimate, always labelled.
- **Unusual change** needs 5+ complete periods; it compares the latest change with every earlier one.
- **Customers** need a customer column and a date. Customers are counted, never named.

## Web links and refresh
Import from an https link (Google Sheets shared as "anyone with the link" works). Only public
addresses are allowed and no credentials are sent. Tick "remember" to allow `POST /api/datasets/{id}/refresh`,
which creates a new dataset to review; swap it into a project with `.../tables/{alias}/replace`
(needs confirmation and identical columns). The remembered link is stored on the server: do not use
links that contain secrets.

## AI-written summary (optional)
`POST .../briefing/narrative` sends finding sentences and figures (no rows, no customer names) to
your configured AI provider. Only paragraphs whose numbers all appear in the cited facts are kept.

## Limits (v1)
One table, no joins, no AI-written narrative, PDF font covers Latin and the rupee sign only.
