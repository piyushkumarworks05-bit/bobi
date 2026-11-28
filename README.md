# BOBI

BOBI reads a sales file and asks plain questions about anything unclear. It then shows insights with evidence for every number.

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

The analysis workers need Linux with libseccomp. On Windows, run the full suite in WSL2.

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
| `GEMINI_API_KEY` | No | Only the engine's live-question features use it. The product flow does not need it. |
| `GEMINI_MODEL` | No | Overrides the default Gemini model. |

### Frontend (`frontend/.env.local`)

| Variable | Required | What it does |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | Yes | Backend address, e.g. `http://localhost:8000`. |
| `NEXT_PUBLIC_USE_MOCK` | Yes | `false` uses the real backend. Any other value uses the bundled sample data. |
| `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` | For sign-in | Clerk publishable key. If empty, the app runs in demo mode. |
| `CLERK_SECRET_KEY` | For sign-in | Clerk secret key, used server-side only. |

## Try the full flow

1. Sign in.
2. Create a project.
3. Upload `backend/tests/fixtures/ecommerce_orders_messy.csv`.
4. Answer the questions (you can undo an automatic fix on the Changes page before confirming).
5. Confirm, then read the insights, open a finding's evidence and view the dashboard.
