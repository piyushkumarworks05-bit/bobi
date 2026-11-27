# Local private pilot

## Header-warning update

The November 18 update adds the supplied header and skipped-row warnings, regression tests,
and Git ignore rules for local secrets and grading material. See
`docs/header-validation.md` for test results and heuristic limits.

To update an existing Windows installation, extract the updated ZIP into a temporary folder.
Copy `analyst_engine/ingestion.py`, `tests/test_ingestion_header.py`, `.gitignore`, `README.md`,
`PILOT.md` and `docs/header-validation.md` into their matching locations in your existing
`data-analysis-engine` project. Keep your existing `.env` and Compose project folder. Then run:

```powershell
docker compose up --build -d
```

Refresh the page after startup. The new flags appear under **Observed flags** on new CSV/Excel
imports. Re-import an earlier file to check it with this update; saved versions are unchanged.
The existing named data volume is reused. No volume deletion or data migration is required.

## Pilot capabilities

This release adds guided file selection, measure definitions with explicit conditions and
optional currency conversion, reviewed join-key selection, plain-language definition previews,
saved-question history and a persistent sample limit. Existing advanced editors remain available
for less common operations. The engine's approval and verification gates still apply.

## Windows with Docker Desktop

Use Linux containers. From the extracted project folder:

```powershell
# Set GEMINI_API_KEY through your terminal's environment or a local, untracked .env file.
docker compose up --build
```

Open http://localhost:8000. Compose binds only to the local machine. The named `analyst_data`
volume retains originals, approved versions, settings and audit history across restarts.
`docker compose down` stops the application. Removing the volume deletes that saved state;
do not use the volume-deletion option when preserving work.

The image runs as a non-root user, uses a read-only root filesystem and a temporary worker
directory, and installs libseccomp for the existing worker restriction. The Docker launch
configuration has not been built or executed in this environment because Docker is unavailable.
It must pass a local container smoke test before being treated as validated.

## Linux / WSL2 without Docker

Install Python 3.11+ and libseccomp2, then:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
analyst-engine --data-dir data serve --port 8000
```

Use `GEMINI_API_KEY` in the backend environment. A configured key is not proof of a successful
live provider call; the interface distinguishes those states. No key value is exposed by the
readiness endpoint. Samples default to the existing engine setting; save zero in the guided
sampling control to send no source row samples. That setting persists after restart.

## Review the full flow

1. Upload a file and review its profile and findings. Approve cleaning through the existing flow.
2. Select the project's files using the checkboxes, create a project and explicitly approve its
   latest data versions after profile review.
3. Open “Metric definitions and join keys.” Enter the measure name and meaning, choose its
   table, calculation and value column, and add any explicit status/date/number conditions.
4. Preview the definition. Check the human-readable summary and confirm the shown definition.
   A definition with no conditions deliberately includes all rows; no business filter is guessed.
5. For two tables, choose the keys, expected relationship and row-retention policy, then preview
   and confirm the join. Runtime checks can still block unsafe cardinality.
6. Ask a question. Review its interpretation, metric, filters and data versions before approving.
7. Inspect the result and every verification outcome. Open unresolved findings before relying
   on a preliminary answer. Use the query audit link for exact code and contributing row IDs.
8. Reopen a question from history or replay it. Stale records cannot be run from the UI; ask
   again when data or definitions change. Failed replay checks remain visible.

## Validation and remaining work

See `docs/pilot-validation.md`. Backend tests cover the existing full analysis flow, secret-free
readiness, persisted settings, invalid-setting rejection and project-scoped history. JavaScript
syntax has been checked. Browser interactions and the Docker image remain unverified.

Live Gemini testing is pending a key. Independent external grading remains pending its outside
bank path and was not rerun or consulted during this UI work. The earlier Module 5 source freeze
is a historical record for that release, not a claim that this pilot revision has been graded.

This is a local single-user pilot. Public authentication, multiple-user isolation, background
job management, production backups/monitoring, broader query coverage and later insights are
still separate work. Do not interpret this package as a deployed public application.
