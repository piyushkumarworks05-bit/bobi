# Accounts and per-user data

Local single-user use needs no account. For a shared or hosted install, turn on login:

```bash
analyst-engine --data-dir data create-user priya          # prompts for a password (min 10 chars)
analyst-engine --data-dir data serve --require-login      # or ANALYST_REQUIRE_LOGIN=1
```

Open the page; it asks you to sign in. Each account gets its own engine and its own folder
(`data/users/<id>/`): originals, DuckDB tables, approved versions, definitions, saved questions and
audit history. No route can reach another account's data, because every request is served by the
signed-in user's engine (verified against a real running server: a second user sees 0 datasets and
gets an error for the first user's dataset id).

## Operator commands

| Command | What it does |
| --- | --- |
| `create-user NAME` | Creates an account. Password from `ANALYST_NEW_PASSWORD` or a prompt. |
| `set-password NAME` | Replaces the password and ends that user's sessions. |
| `delete-user NAME [--purge]` | Removes the account. `--purge` also erases its data folder. |
| `list-users` | Lists accounts (never passwords). |

Self-service sign-up is **off** unless `ANALYST_ALLOW_SIGNUP=1`.

## What it protects

- Passwords: salted scrypt hashes; plain text is never stored.
- Sessions: random tokens stored only as SHA-256 digests; 12-hour expiry; HttpOnly,
  SameSite=Strict cookie, `Secure` when served over HTTPS or `ANALYST_COOKIE_SECURE=1`.
- Sign-in attempts: 5 failures in 5 minutes per username and address locks that pair out.
  Unknown usernames take the same time as wrong passwords.
- Existing protections stay: writes need the `X-Review-Intent` header and a same-origin request.
- Everything except the page shell and `/api/auth/*` returns 401 without a session.

## Serving beyond your own machine

`--host` other than loopback is refused unless `--require-login` is set. Then put an HTTPS reverse
proxy in front, and set `ANALYST_ALLOWED_HOSTS=your.domain` and `ANALYST_COOKIE_SECURE=1`.
Docker: set `ANALYST_REQUIRE_LOGIN=1` in compose and run `docker compose exec analyst analyst-engine
--data-dir /data create-user NAME`. Docker was not available when this was written, so the compose
changes are untested.

## Limits you should know

- The reviewer name typed in forms (`actor`) is still self-declared. The signed-in account is
  not yet written into each audit event. Treat per-user folders, not the `actor` label, as the
  identity boundary.
- One AI provider key is shared by the whole server, so all users' questions use (and bill to)
  the same key. Disclosed sample rows go to the provider as before.
- No encryption at rest, password reset by email, two-factor sign-in, or admin web page.
  A lost password is reset by the operator with `set-password`.
- Sign-in throttling is in memory and per process.
- Run one server process per data directory.
