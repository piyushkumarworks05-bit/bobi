# Launch checklist

## Run
- One process per data folder (`--workers 1`); a lock refuses a second one. Scale by user groups,
  each with its own folder, not by workers.
- Put HTTPS in front (Caddy/nginx) and set `ANALYST_COOKIE_SECURE=1`.
- Upload size: enforce at the proxy too (e.g. 25 MB). Leave `ANALYST_MAX_CELLS` unset: the default follows memory.
- Login: use the engine's own (`ANALYST_REQUIRE_LOGIN=1`) or a trusted front end that does sign-in.
- Keep API keys in environment variables, never in the data folder.
- Encrypt the disk/volume (docs/ENCRYPTION.md).

## Web links and AI
- Never set `ANALYST_ALLOW_LOCAL_URLS` in production: it switches off the private-address block.
- Outbound links need direct HTTPS egress from the server (no proxy support).
- The AI summary and free-form questions need `ANALYST_PROVIDER` and its key; they send aggregated
  figures or the plan context to that provider. Test once with your real key before launch.

Run `python scripts/live_check.py` once with your real key (see the file header). It uses made-up
data only and prints PASS / WARN / FAIL for the briefing, the AI summary and a free-form question.

## Watch
- Liveness: `/healthz`. Readiness: `/readyz` (503 when disk is short or the database fails;
  `ANALYST_MIN_FREE_MB`, default 200).
- Logs: one JSON line per request on stdout with `id`, `status`, `ms`. Quote the `X-Request-ID` when debugging.
- 429 with `Retry-After` means the heavy-work queue is full (`ANALYST_MAX_HEAVY`, `ANALYST_MAX_QUEUE`, `ANALYST_MAX_PER_USER`).

## Back up
1. Stop the server. 2. `analyst-engine --data-dir DATA backup --out backup.tar.gz`. 3. Copy it off the machine.
Restore: `analyst-engine --data-dir DATA restore-backup backup.tar.gz` (add `--force` to replace; the old
folder is kept beside it). Test a restore before you need one.

## Before real customers
Build and run the Docker image once; try a real file of the kind your users have; set one alert on `/readyz`.


## Scheduled refresh (0.8.0)
To use watches, run this from cron (for example every hour) against the same data folder:

    python -m analyst_engine.cli --data-dir /path/to/data run-watches

Alerts appear in the "Sign-off, refresh and alerts" panel (GET /api/alerts). The command exits
after one pass and refreshes at most 5 watches per run. Do not set ANALYST_ALLOW_LOCAL_URLS in production.

## Database source (1.0.0, optional)
Set `ANALYST_DB_<NAME>` (for example ANALYST_DB_SHOP) as a host secret to a PostgreSQL URL such as
`postgresql://reader:PASSWORD@host:5432/db?sslmode=require`. Use a role with SELECT only on the
tables you want to expose. Never put this value in the data folder, the browser or chat. Install
`psycopg2-binary` (`pip install 'analyst-engine[database]'`). Optional: ANALYST_DB_MAX_ROWS,
ANALYST_DB_TIMEOUT_SECONDS. Tested here against a real local PostgreSQL 16, not your hosting.
