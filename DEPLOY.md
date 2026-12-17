# Going live

BOBI runs in two parts:

- **Frontend** (Next.js) on Vercel at, for example, `https://bobi.example.com`.
- **Backend** (the analysis engine) on a Linux server with Docker at, for example, `https://api.example.com`. [Caddy](https://caddyserver.com) sits in front of it and handles HTTPS on its own.

The backend can't run on serverless hosting, for two reasons:

- It stores every project on disk.
- Its analysis workers need Linux with libseccomp.

Replace `example.com` with your own domain throughout.

## What you need

| Item | Notes |
|---|---|
| A domain | You must be able to edit its DNS records. |
| A Linux server | Ubuntu 22.04 or later with 2 vCPU, 4 GB RAM and a 40 GB disk. The engine container is capped at 2 GB. |
| A Clerk account | You'll create a **production** instance in step 1. |
| A GitHub repository | Vercel and the server both pull the code from it. |
| A Vercel account | The free tier is enough to start. |

## 1. Clerk production instance

1. In the Clerk dashboard, switch the application to **Production**, then enter your domain (`example.com`).
2. Add the DNS records Clerk lists, then wait until Clerk shows them as verified.
3. Copy these three values:
   - **Publishable key**, which starts `pk_live_`, for Vercel.
   - **Secret key**, which starts `sk_live_`, for Vercel.
   - **Frontend API URL**, for example `https://clerk.example.com`, for the server's `ANALYST_AUTH_ISSUER`.
4. Under **Domains → Allowed origins**, or the equivalent setting, make sure `https://bobi.example.com` is allowed.
5. If you use Google or another social sign-in, production needs **your own OAuth credentials** for each provider. Clerk's shared development credentials don't work in production.

## 2. Backend server

1. Create a DNS **A record** for `api.example.com` that points at the server's IP.
2. On the server:

   ```bash
   # Docker (official convenience script)
   curl -fsSL https://get.docker.com | sudo sh
   sudo usermod -aG docker $USER && newgrp docker

   # Firewall: SSH plus web traffic only
   sudo ufw allow OpenSSH && sudo ufw allow 80 && sudo ufw allow 443 && sudo ufw enable

   # Code and settings
   git clone https://github.com/<you>/<repo>.git bobi
   cd bobi/deploy
   cp .env.example .env
   nano .env        # fill in API_DOMAIN, ANALYST_AUTH_ISSUER, ANALYST_CORS_ORIGINS
   chmod 600 .env

   docker compose up -d --build
   ```

3. Check that it's up. The first certificate can take a minute.

   ```bash
   curl https://api.example.com/api/v1/health      # → {"status":"ok"}
   docker compose ps                                 # analyst should be "healthy"
   ```

`compose.yaml` won't start unless `ANALYST_AUTH_ISSUER` and `ANALYST_CORS_ORIGINS` are set. Without an issuer, the API would run as a single shared user with no sign-in check.

## 3. Frontend on Vercel

1. In Vercel, choose **Add New → Project**, import the repository, and set **Root Directory** to `frontend`.
2. Add these environment variables (Production):

   | Name | Value |
   |---|---|
   | `NEXT_PUBLIC_API_BASE_URL` | `https://api.example.com` |
   | `NEXT_PUBLIC_USE_MOCK` | `false` |
   | `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` | `pk_live_…` |
   | `CLERK_SECRET_KEY` | `sk_live_…` |
   | `NEXT_PUBLIC_CONTACT_HREF` | `mailto:you@yourdomain.com` |

3. Deploy. Then go to **Settings → Domains**, add `bobi.example.com`, and create the DNS record Vercel shows.

`NEXT_PUBLIC_*` values are built into the app. If you change one, redeploy.

## 4. Check the live site

1. Open `https://bobi.example.com` and sign up.
2. Create a project, then upload `backend/tests/fixtures/ecommerce_orders_messy.csv`.
3. Answer the questions, confirm, and check the insights, a finding's evidence, and the dashboard.
4. Sign in as a second user and make sure they can't see the first user's project.

If a call fails, the browser console and `docker compose logs analyst` show why. The common causes are:

| Symptom | Fix |
|---|---|
| "Can't reach the engine" | Wrong `NEXT_PUBLIC_API_BASE_URL`, or DNS/HTTPS not ready yet. |
| CORS error in the console | `ANALYST_CORS_ORIGINS` must match the site's address exactly: `https://`, no trailing slash. |
| 401 "Sign in again" | `ANALYST_AUTH_ISSUER` isn't the production Frontend API URL. |
| "Cross-origin writes are disabled." | Same as the CORS fix. |
| "Too many requests…" | The visitor hit a rate limit. It clears within the window (1 to 10 minutes). Raise the `events` numbers in `deploy/Caddyfile` if real users hit it. |

## Running it

**Logs:** `docker compose logs -f analyst`. Each request is one JSON line with its `id`, `path`, `status` and `ms`. Every API reply carries the same id in its `X-Request-ID` header, and an unexpected error also shows it as `request_id`.

**Update to the latest code:**

```bash
cd ~/bobi && git pull && cd deploy && docker compose up -d --build
```

Vercel redeploys the frontend on every push.

**Backups.** Every user's projects and files live in the `bobi_analyst_data` Docker volume. Back it up daily, and keep copies off the server.

```bash
docker run --rm -v bobi_analyst_data:/data:ro -v "$PWD":/backup alpine \
  tar czf /backup/bobi-$(date +%F).tgz -C /data .
```

Restore into a stopped stack:

```bash
docker compose down
docker run --rm -v bobi_analyst_data:/data -v "$PWD":/backup alpine \
  sh -c "rm -rf /data/* && tar xzf /backup/bobi-YYYY-MM-DD.tgz -C /data"
docker compose up -d
```

`docker compose down -v` **deletes all data**. Never pass `-v` unless that's what you mean to do.

**Monitoring.** Point an uptime checker, such as UptimeRobot or Better Stack, at `https://api.example.com/api/v1/health`.

## Limits to know

- The engine runs **one worker process on one server**. That suits a pilot or early users. Uploads, confirms and undos go through the engine's work gate: on a 2 GB server one runs at a time, up to 8 wait in line (for at most 5 minutes), and each person can have 2 running or waiting. When it's full, people see "The analyst is busy right now. Try again in a minute." Heavier concurrent use needs a bigger server; tune with `ANALYST_MAX_HEAVY`, `ANALYST_MAX_QUEUE` and `ANALYST_MAX_PER_USER` (see `backend/docs/LIMITS.md`).
- **Uploads:** up to 25 MB per file, 100,000 rows, 500 columns and 2,000,000 cells (rows × columns), set in `deploy/compose.yaml`. The app checks file size before uploading, and Caddy stops anything over 26 MB at the proxy. To raise the size cap, change `ANALYST_MAX_BYTES`, the `request_body max_size` in `deploy/Caddyfile` and the frontend's check together. Raise the cell cap only with more server memory. Files with column names but no rows are refused with a plain message.
- **Rate limits per visitor IP** (in `deploy/Caddyfile`): 20 uploads and 30 new projects per 10 minutes, 120 changes a minute, 600 requests a minute in total. The app polls every 1.5 s while a file is processed, about 40 requests a minute, so normal use stays well under the limits. Over a limit, people see "Too many requests. Please wait a minute and try again." If the server sits behind another proxy or CDN (for example Cloudflare), every visitor shares the CDN's IP. In that case, set Caddy's `trusted_proxies` server option first (the limits key on `{client_ip}`), or these limits will block everyone together.
- **One server per data folder.** A second engine process on the same data refuses to start, so stop the old container before starting another one on the same volume.
- **Only `/api/v1` is public.** The engine also has internal routes that don't check sign-in, including the business briefing, importing from a web link, and the `/healthz` and `/readyz` checks. Caddy answers 404 for anything outside `/api/v1`. Never publish port 8000 or remove that rule.
- **Ask your data** needs an AI key in `deploy/.env`: `GEMINI_API_KEY`, or `ANALYST_PROVIDER=openai` with `OPENAI_API_KEY`. Without one, the page says Ask isn't switched on and everything else works. How it behaves:
  - It opens once a project is ready (questions answered and confirmed).
  - Asking a question counts as approving the plan, and the reply says how the question was read.
  - The first question confirms the project's starter metrics (total revenue, row count). That step is recorded in the project's audit log.
  - The AI never computes a number. The engine runs the query and checks the result. Groups with fewer than 5 rows are refused rather than guessed. If a check fails, the reply says so and gives no number.
  - Questions go through the same work gate as uploads and confirms.
  - Each question sends the column names, a small profile and a few sample rows to your AI provider. The Privacy page says so. Use a paid API plan: on some free plans the provider may use what it receives to improve its models.
- `/styleguide` is public and kept out of search results. Remove the `frontend/src/app/styleguide` folder if you don't want it online.
- **Deleting a project** (options button next to the project name) removes its file, every version, answers and analysis from the server at once. Copies stay in your backups until they rotate; the Privacy page says so.
- The Privacy and Terms pages describe how the product really works, but they are drafts, not legal advice. Add your business name and governing law, set `NEXT_PUBLIC_CONTACT_HREF`, and have them reviewed before inviting users, because people upload real sales data.

## Test the stack before deploying (optional)

You can run the same containers on your own machine with Docker Desktop:

```bash
cd deploy
# Sign-in off and plain HTTP on :8088, for a local test only
ANALYST_AUTH_ISSUER=x ANALYST_CORS_ORIGINS=http://localhost:3000 API_DOMAIN=:80 \
  docker compose -p bobi-test -f compose.yaml -f compose.local-test.yaml up -d --build
python smoke_test.py http://localhost:8088
docker compose -p bobi-test down -v
```

`smoke_test.py` runs the whole flow through the API: create, upload, answer, confirm, then read the insights and dashboard. Against a live server with sign-in on, pass a session token with `--token`.

## Single Linux server option

For a fresh deployment, run both services on one VM instead of using Vercel.
Point APP_DOMAIN and API_DOMAIN (bare hostnames) at the VM with DNS A records.
Complete Clerk production DNS verification first. Follow the server setup above,
then set the extra fields in deploy/.env from the example. Set ANALYST_CORS_ORIGINS
to https:// followed by APP_DOMAIN. Use a mailto: link for NEXT_PUBLIC_CONTACT_HREF.
Keep all keys on the server. Use GEMINI_API_KEY for Gemini.

From deploy/ run:

    docker compose -f compose.yaml -f compose.single.yaml up -d --build

Check both the homepage and API health over HTTPS, then follow the live checks above.
Use both -f options for subsequent Compose commands. Rebuild after changing public settings.
