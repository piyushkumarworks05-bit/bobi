# BOBI consulting integration

Release candidate. The overlay contains selected files only and requires the existing BOBI source tree. No secrets, engine packages, landing assets or project data are included. The original engine files stay in place. The backend container selects the consulting adapter on Render and the pilot entry point when hosted configuration is absent.

## Review workflow

1. Run the backend from backend with the existing hosted environment and sh start-consulting.sh on Linux. The ASGI factory is bobi_consulting:create_app. Keep the single worker and the existing Supabase ownership and snapshot configuration. Use a staging deployment before switching a public service. Deploy the matching frontend from frontend with its hosted environment. Mock mode cannot validate data or AI services.
2. Create a project with a business goal. Import a file, a public Google Sheets or HTTPS snapshot, or a configured PostgreSQL source. Check headers and sheet name. Choose the order-status rule and review required questions.
3. Under Insights open Business briefing and advanced analysis. Confirm the selected measure, currency, period, date format, dimensions, quantity and customer identifiers. Inspect the verification status, evidence, scope and skipped choices. Newly confirmed projects use a single reviewed version after status exclusions. Existing projects with older exclusions require reimport for consistent scope.
4. Download the native PDF for the confirmed briefing. The general PDF and PPTX are separate project summaries with configurable headings and colors. The deck includes editable dashboard charts. Excel includes reviewed rows and, when available, verified briefing periods and forecast values. Treat the workbook and JSON audit as private.
5. Try a briefing question or explicitly share findings for a checked AI summary. Provider selection and transport fallback use the existing engine. The 30, 60 and 90 day checklist proposes actions. No measured intervention effect is implied.
6. In Dashboard use Explore data and build a chart. Filters and aggregation apply only to the custom view. Open a group to see up to 50 rows. Saved views are project-scoped.
7. In Ask your data select SQL. The SQLite editor uses text columns, a 500-row preview and explicit CAST for numeric ordering. The optional lookup table is a second ready project from the same account. Saved SQL does not retain its lookup binding. Recheck join cardinality. The AI path separately uses validated DuckDB plans with approval.

## Deployment boundaries

PostgreSQL table access defaults to none. Configure BOBI_SOURCE_ACCESS as a server-only JSON map from Supabase user UUID to named sources. Each named value is an array of connection name, schema and table. Connection names refer to existing ANALYST_DB_ environment entries. Use read-only accounts. No database password belongs in the browser. Public links are fetched once with the engine's HTTPS checks and the hosted file cap. Do not enable local URL access. Review the privacy notice, provider data handling, source permissions, quota controls and monitoring before release.

Windows SQL uses a separate subprocess for approved canonical plans, including the comparison and replay workflow. It depends on internal engine interfaces and is not a replacement for Linux syscall isolation. The Linux path remains the original engine worker. Use the Linux worker in production. The user SQL editor is a separate in-memory SQLite implementation. Execute untrusted workload and concurrency tests before public deployment.

## Additional workflows

- Approve a comparison from a verified briefing with two complete periods, review its SQL and choose an industry. Select a product column to enable price and quantity analysis. Inspect each stage, enter dated observations at context, and review exceptions. Hypothesis generation and presentation require an AI service. Replay uses the original engine checks. Regenerating the briefing resets the active investigation and invitation.
- Exchange encrypted .bobi sign-off files. Reviewers find their account ID on Home. A project owner downloads the request and shares it privately. The named reviewer downloads a response for the owner to apply. Files expire after seven days. The server binds each response to one invitation and rejects reuse. File exchange does not grant workspace access.
- The baseline includes seasonal repeat where history supports it. Compare horizons up to twelve periods, validation errors and historical ranges. The optional cash-flow model requires a revenue measure, cost and growth assumptions. Treat the modeled outcomes as scenarios.
- Opt in to monitoring when importing a public link or approved PostgreSQL source. The app polls while open and visible. A changed source produces a new project for human review. Background polling requires a separate subscription and configured worker.
- SQL assistance shares schema and the user's question plus optional current SQL with an AI provider. The preview uses EXPLAIN QUERY PLAN. The user executes the draft separately.

## Advanced analysis

Inside Insights, open Business briefing and advanced analysis, then Forecasts, customers, benchmarks and data recovery. Analyses use the reviewed table. Older projects may retain pre-exclusion data as indicated in Insights. Ridge scenarios aggregate monthly totals and compare rolling one-step errors with a last-value baseline. Customer inactivity uses three months without a purchase. Estimated revenue lifetime assumes constant first-lapse risk and excludes margin and discounting.

World Bank comparisons use annual sector value added growth for one country and year. Supply matching annual growth percentages only. Custom references require a source. XLSX discovery checks first-row headings in visible sheets for overlapping keys and does not merge sheets. Restoration copies a historical table through CSV into a new project. It does not copy annotations, relationships, workbook formulas or analysis history.

## Optional scheduled worker

Run python bobi_scheduler.py hourly from backend using an isolated trusted cron environment with the same dependency set and data access configuration. Keep the service role out of the web client. Set SUPABASE_URL, WORKSPACE_SECRET, BOBI_SERVICE_ROLE_KEY (legacy server role JWT), BOBI_SCHEDULE_OWNERS (comma-separated account UUIDs), BOBI_SENDER (verified Brevo sender), BOBI_SMTP_LOGIN and BOBI_SMTP_PASSWORD through a server secret manager. Set matching database access variables for approved database sources. Do not commit credentials. No external scheduler is provisioned by this repository.

A ready monitored project must also opt in on Home. Checks are due daily. A change or failed fetch queues a generic notification for the confirmed account email. A failed mail attempt is retried on the next pass. A concurrent revision after delivery may cause duplicate email. Monitor worker exit codes and workspace size. Test with a staging owner before enrolling users.

## Acceptance scope

Tests use simulated AI and SMTP, real local SQL, an encrypted hosted workspace with simulated Supabase, and a 15,000-row analytics case. Live provider-by-provider checks, live email and concurrency testing require deployed infrastructure.

## Local checks

Run npm run typecheck -- --incremental false in frontend. Run python -m pytest tests/test_bobi_performance.py tests/test_bobi_question_bank.py tests/test_bobi_models.py tests/test_bobi_sql.py tests/test_bobi_consulting.py tests/test_bobi_forecast.py tests/test_bobi_investigation.py tests/test_hosted.py in backend with the project dependencies. The hosted tests mock Supabase, remote fetch and model responses. SQL computation and report rendering run locally. These checks do not establish live service availability.
