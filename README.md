# BOBI

BOBI reads a sales file and asks plain questions about anything unclear. It then shows insights with evidence for every number.

**Live demo:** [bobi-app.netlify.app](https://bobi-app.netlify.app). Choose "Continue with demo" to try it with sample data. The demo runs the frontend only, so uploads and AI answers need the full deploy described in [DEPLOY.md](DEPLOY.md). It is hosted on Netlify from `frontend/netlify.toml`.

- `frontend/`: the Next.js app, covering the landing page, sign-in, projects, questions, insights, dashboard and changes.
- `backend/`: the Python analysis engine (FastAPI). Its product API lives under `/api/v1`. See [backend/README.md](backend/README.md) for the engine itself.

## Run it locally

Use two terminals.

### 1. Backend (port 8000)

Requires Python 3.11+.

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[test]"
$env:ANALYST_CORS_ORIGINS = "http://localhost:3000"
$env:ANALYST_AUTH_ISSUER = "https://<your-clerk-frontend-api>"   # from the Clerk dashboard; omit for local single-user mode
.venv\Scripts\python.exe -m uvicorn analyst_engine.api:create_app --factory --port 8000
```

Check it: <http://localhost:8000/api/v1/health> should return `{"status":"ok"}`.

### 2. Frontend (port 3000)

Requires Node 22+.

```powershell
cd frontend
npm install
copy .env.example .env.local    # then fill in the values listed below
npm run dev
```

Open <http://localhost:3000>.

To run the frontend on its bundled sample data without a backend, set `NEXT_PUBLIC_USE_MOCK=true`.

If sign-in keeps sending you back to `/sign-in`, check the dev server log for `UNABLE_TO_VERIFY_LEAF_SIGNATURE`. That error means something on the machine (antivirus or a corporate proxy) is intercepting HTTPS. Start the dev server so Node trusts the system certificates:

```powershell
$env:NODE_OPTIONS = "--use-system-ca"
npm run dev
```

### Tests

```powershell
cd backend
.venv\Scripts\python.exe -m pytest
```

The analysis workers need Linux with libseccomp. On Windows, run the full suite in WSL2. Native Windows can't run the sandboxed workers (`WinError 10038`), so about 120 worker tests fail there. On Linux the full suite should pass, with 12 skipped because they need an external grading bank. Run it there after changing the engine.

```powershell
cd frontend
npm run typecheck
```

## Environment variables

Never commit `backend/.env` or `frontend/.env.local`.

### Backend

| Variable | Required | What it does |
|---|---|---|
| `ANALYST_CORS_ORIGINS` | Yes, for the frontend | Comma-separated origins allowed to call the API from a browser, e.g. `http://localhost:3000`. These also count as authorized parties for session tokens. |
| `ANALYST_AUTH_ISSUER` | Yes, for sign-in | The Clerk issuer URL. When set, every `/api/v1` call (except `health`) needs a valid `Authorization: Bearer` token, and users only see their own projects. When empty, the API runs as a single local user. |
| `ANALYST_AUTH_JWKS_URL` | No | Overrides the signing-key URL. Defaults to `<issuer>/.well-known/jwks.json`. |
| `ANALYST_DATA_DIR` | No | Where projects and data are stored (pilot launcher only). Defaults to `data`. |
| `ANALYST_PROVIDER` | No | AI provider for Ask your data: `gemini` (default) or `openai`. |
| `GEMINI_API_KEY` | For Ask | Turns on Ask your data with Gemini. Without a key, Ask replies that it isn't switched on; uploads, questions, insights and the dashboard don't need it. |
| `GEMINI_MODEL` | No | Overrides the default Gemini model. |
| `OPENAI_API_KEY` | For Ask | Turns on Ask your data when `ANALYST_PROVIDER=openai`. `OPENAI_MODEL` and `OPENAI_BASE_URL` (any OpenAI-compatible host) are optional. |

### Frontend (`frontend/.env.local`)

| Variable | Required | What it does |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | Yes | Backend address, e.g. `http://localhost:8000`. |
| `NEXT_PUBLIC_USE_MOCK` | Yes | `false` uses the real backend. Any other value uses the bundled sample data. |
| `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` | For sign-in | Clerk publishable key. If empty, the app runs in demo mode. |
| `NEXT_PUBLIC_CONTACT_HREF` | Before launch | Where Contact, Talk to us, Privacy and Terms point, e.g. `mailto:you@yourdomain.com`. Defaults to a placeholder. |
| `CLERK_SECRET_KEY` | For sign-in | Clerk secret key, used server-side only. |

## Before going live

The full step-by-step deployment (server, HTTPS, Vercel, Clerk, backups) is in [DEPLOY.md](DEPLOY.md). The production Docker setup lives in [`deploy/`](deploy/).

- **Clerk production keys.** Development keys (`pk_test_…`) load Clerk from a `*.clerk.accounts.dev` domain, which sets a third-party cookie. Lighthouse then scores Best Practices at 77 on the sign-in pages. Create a production instance in the Clerk dashboard on your own domain, and use its `pk_live_…` / `sk_live_…` keys. Then set `ANALYST_AUTH_ISSUER` to the production issuer.
- **Search engines.** `robots.ts` and `noindex` keep `/app`, `/sign-in`, `/sign-up`, `/privacy`, `/terms` and `/styleguide` out of search results on purpose. Lighthouse's "is-crawlable" check flags those pages for exactly that reason. The landing page is indexable.
- Set `ANALYST_CORS_ORIGINS` to your real frontend origin.

## Quality checks (Phase 6)

| Budget | Result |
|---|---|
| Landing LCP / CLS, mobile on slow 4G | 1.3 s / 0.00 |
| JS for `/`, gzip, excluding the lazy 3D chunk | ~190 KB |
| Lighthouse accessibility | 100 on every page |
| Text contrast in light and dark | ≥ 4.5:1 everywhere |
| Layout from 375 px to 1440 px | no sideways scrolling |
| Reduced motion | every animation is turned off or plays once |

## Try the full flow

1. Sign in.
2. Create a project.
3. Upload `backend/tests/fixtures/ecommerce_orders_messy.csv`.
4. Answer the questions (you can undo an automatic fix on the Changes page before confirming).
5. Confirm, then read the insights, open a finding's evidence and view the dashboard.
6. With an AI key set, open Ask your data and try a starter question, for example "What is the total revenue by channel?". The reply shows a table, a chart when the answer is split into groups, and the rows behind it.

`DELETE /api/v1/projects/{id}` deletes a project for good: its project file, the uploaded original (unless another project uses the same file), every version, answers and analysis records. Other users get 404.

Ask uses `GET /api/v1/projects/{id}/chat/suggestions` (starter questions built from the file's columns) and `POST /api/v1/projects/{id}/chat` with `{"message": "..."}`. Both answer 409 until the project is ready.
