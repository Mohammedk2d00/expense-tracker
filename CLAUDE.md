# Expense Tracker: instructions for Claude

Read this and `PROGRESS.md` at the start of every session, on any machine.

## Source of truth
- Features, scope, schedule and data model: the private Notion page **"Expense Tracker — PRD"** (link in
  `CLAUDE.local.md`). Don't restate it here; read it when a feature is discussed.
- Server-specific details (live URL, paths, install command) live in **`CLAUDE.local.md`**, which is git-ignored.
  **This repo is public: never commit hostnames, IPs, personal paths, emails or secrets.**
- Where we are: `PROGRESS.md`. Update it at the end of every session (status, session log, next step).

## How we work
Changed 2026-11-28: **finishing fast is the goal; learning is no longer a goal.**
- The owner is the **architect**. Claude writes all the code.
- Real design choices (data model, user-visible behaviour, stack): lay out the options briefly with a recommendation;
  the owner decides. Everything else: just build it, no approval needed per edit.
- No beginner explanations or quizzes. After a feature: short summary of what changed and how it was tested.
- Update `PROGRESS.md` at the end of every session.

## Project facts
- Stack: FastAPI JSON API, SQLite (plain `sqlite3`, no ORM), pytest; React + TypeScript (Vite) frontend with
  React Router and Chart.js, styled by our own `frontend/src/theme.css` (dark theme, lime accent, CSS variables;
  no CSS framework). Python venv in `.venv/`.
- `main.py`: only builds the app (middleware, routers, migrations, frontend). The backend lives in `app/`:
  `db.py` (DB_PATH, get_conn, MIGRATIONS, run_migrations), `config.py`, `security.py` (require_auth, CurrentUser,
  AdminUser, headers, compression), `models.py` (Pydantic), `common.py` (money in minor units, months, ownership checks),
  `web.py` (serves frontend/dist), `routers/` (expenses, incomes, categories, budgets, goals, recurring, reports, currency,
  login, users). Tests import `from app import db as database` (a local `db` variable is common in tests).
- `app/connector.py`: read-only Claude connector (MCP, `mcp` 2.x `MCPServer`) at `POST /mcp` for the admin's own data.
  Auth = `Authorization: Bearer <key>` (key made on Settings with a fresh 2FA code, only its hash stored in
  `connector_keys`), not the cookie; exempt from the Origin check (no cookie involved). Tools reuse the router
  functions with the key owner's user row. Started in `main.py`'s lifespan (tests: `with client:`).
- `app/cycles.py`: a "month" runs from payday to payday (an income with `is_salary` starts it; a month without one
  yet is expected on the last salary's day of the month; before any salary, the 1st). Month keys stay `YYYY-MM`.
  Every report, rollover and alert gets its date ranges from `Cycles`, never from `f"{month}-01"`.
- `auth.py`: password hashing (scrypt), TOTP 2FA, sessions, lockout, audit log. `manage.py`: account CLI.
- `rates.py`: live USD->IQD rate (Frankfurter/CBI, fallback open.er-api.com; cached 1 h in `exchange_rate`), `convert`.
  Currencies: every expense/income has `currency` (USD|IQD) and `iqd_per_usd` = the rate on the day it was saved
  (never changed later). Reports convert into the person's `main_currency`; a person may set `rate_override`.
  Savings categories (`kind = 'savings'`) count as "put aside", not spending; goals track one savings category.
  Tests stub `rates.fetch_live` (conftest) so they never call the internet. At the end it serves
  the built React app from `frontend/dist`, with unknown non-`/api` paths falling back to `index.html`.
- `frontend/src/`: `api.ts` (every API call, types, formatting, category colours), `useLoad.ts` (data-loading hook),
  `charts.ts`, `components/` (`ui.tsx` icons/Money/Modal/Progress, `EntryForm.tsx`, `TransactionList.tsx`, `DueList.tsx`),
  `pages/` (Dashboard, Ledger = Expenses and Income, Budgets, Goals, Repeating, Categories, Settings, Login); `me.ts` = signed-in person context.
  Offline adds: `outbox.ts` (entries added without internet wait in localStorage per person, sent on reconnect, counted
  in the dashboard at once; only name/currency/category names kept for offline start, wiped on sign-out) and
  `public/sw.js` (caches the app's own files only, never `/api`: no money data on the device).
- The Jinja2 pages (`templets/`) were removed on 2026-11-28 when React replaced them.
- `frontend/e2e/`: Playwright browser tests (`npm run test:e2e`); `e2e/server.py` starts the app on a throwaway DB
  with test accounts (owner = admin + 2FA, alice/bob/carol/dave/erin password-only, carol has 120 expenses) and a fixed rate.
- `tests/`: pytest suite against the API; `conftest.py` gives each test a fresh temporary database and an admin
  ("client" = signed in, "anon" = not signed in).
- `cheatsheet.md`: the owner's syntax reference. Keep the owner's "My notes" section untouched.
- The owner's code comments are theirs: never delete or reword them unless asked.

Run:
```bash
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest

# development: two terminals
fastapi dev main.py                  # API on http://127.0.0.1:8000 (docs at /docs)
cd frontend && npm install && npm run dev   # app on http://localhost:5173, /api proxied to :8000

# production-style: one server
cd frontend && npm run build && cd ..
fastapi run main.py                  # app + API on http://127.0.0.1:8000
```

## Deployment
- **One-time:** `sudo BIND=... PORT=... BASE_PATH= bash deploy/install.sh` creates the system user `expense-tracker`
  (no login, no sudo), `/opt/expense-tracker` (read-only code + venv), `/var/lib/expense-tracker` (database, local
  backups), `/etc/expense-tracker` (service.env, backup.env, backup.passphrase) and the systemd units.
- **Ship every change:** `bash deploy/deploy.sh` (tests, frontend build for the configured BASE_PATH, copy to /opt,
  venv update if requirements changed, restart, health check, automatic rollback to `/opt/expense-tracker.prev`).
  Never edit files in /opt by hand.
- **Real data:** `/var/lib/expense-tracker/tracker.db` (not the `tracker.db` in this folder).
- **Accounts on the server:** `bash deploy/manage.sh create-user|reset-password [user]|reset-2fa [user]|sign-out-all|unlock`.
- **Backups:** `deploy/backup.sh`, nightly timer `expense-tracker-backup` (set up by `deploy/backup-setup.sh`), runs as
  the service user; restore with `deploy/restore.sh`.
- Public address: own host via the Tailscale sidecar in `deploy/tailscale/` (app at `/`, `__Host-` cookie), or a path
  behind a reverse proxy (`deploy/expenses.caddy`). Server specifics: `CLAUDE.local.md`.
- Accounts: the first account is the **admin** (2FA required). The admin creates other people on the Settings page
  (no public sign-up); for them 2FA is optional. Admin account changes need a fresh code (`POST /api/auth/confirm`,
  5 minutes per session). **Every person's data is private**: categories, expenses and income carry `user_id`, budgets
  belong to a category. Every query must filter by the signed-in user (`CurrentUser`); ids from requests are checked
  with `own_category_or_404` / `... AND user_id = ?`. `tests/test_users.py` guards this.
- Security rules: every `/api` route needs a session by default (`require_auth` in `app/security.py`); only paths in
  `PUBLIC_PATHS` are open. Never weaken the cookie flags, CSP, Origin check, lockout or 2FA without the owner's OK.

## Safety rules
- Tests must never touch `tracker.db` (the real data). `DB_PATH` env var picks the database file.
- Back up `tracker.db` before any migration that changes existing data, and test it on a copy first.
- Schema changes go in as **new entries at the end of `MIGRATIONS`**. Never edit or remove an old migration.
  `run_migrations()` runs them in one transaction with foreign keys off, then runs `PRAGMA foreign_key_check`.
- User input reaches SQL only through `?` placeholders.
- One git commit per working feature. `*.db` and `.venv/` are git-ignored.
