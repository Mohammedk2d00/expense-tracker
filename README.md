# Expense Tracker

A personal finance web app: record spending and income in **US dollars and Iraqi dinars**, see where the money goes
each month, stay inside budgets and save toward goals. Several people can use one installation, each with private
data, behind a hardened login with optional two-factor sign-in.

Built with **FastAPI + SQLite** on the backend and **React + TypeScript** on the frontend; self-hosted on a home server.

![Dashboard](docs/screenshots/dashboard.png)

<p>
  <img src="docs/screenshots/phone.png" width="240" alt="Dashboard on a phone">
  <img src="docs/screenshots/goals.png" width="560" alt="Savings goals">
</p>

## Features

- **Dashboard per month**: left over, income, spent (vs last month), put aside; spending by category (donut);
  income vs spending for 6 months (bars); budget and goal progress; recent transactions.
- **Expenses and income** with search, category and date filters (kept in the URL), add/edit in a dialog.
- **Two currencies**: every entry is USD or IQD and keeps the exchange rate of the day it was saved. Totals, charts and
  budgets are shown in each person's main currency. The **live official rate** (Central Bank of Iraq via
  [Frankfurter](https://frankfurter.dev), [ExchangeRate-API](https://www.exchangerate-api.com) as fallback) is checked
  hourly; anyone can use their own rate (e.g. the market rate) instead.
- **Budgets** per category, in either currency, flagged when over.
- **Savings categories and goals**: money put aside is counted apart from spending; a goal ("New car: 5,000 USD")
  tracks a savings category, converting deposits in either currency.
- **Accounts**: the admin creates accounts (no public sign-up); everyone's data is private.
- **Security**: scrypt password hashing, TOTP two-factor (required for the admin), hashed session tokens in locked-down
  cookies, per-user lockout, strict CSP, Origin checks, per-user data scoping tested on every route. See
  [SECURITY.md](SECURITY.md).
- Dark theme, animations (all off under the system "reduce motion" setting), works on phones.

| Expenses | Budgets |
|---|---|
| ![Expenses](docs/screenshots/expenses.png) | ![Budgets](docs/screenshots/budgets.png) |

## Tech

| Part | Choice |
|---|---|
| API | FastAPI, Pydantic validation, plain `sqlite3` (no ORM), migrations in `app/db.py` |
| Auth | Python standard library only: `hashlib.scrypt`, RFC 6238 TOTP, `secrets` (QR codes: `segno`) |
| Frontend | React 19, TypeScript, Vite, React Router, Chart.js; hand-written CSS (no framework) |
| Tests | pytest (95 tests: API, security, cross-account access, currencies, migrations) + Playwright browser tests |
| Deploy | systemd service (sandboxed) behind a reverse proxy at a path prefix |

## Run it locally

Needs Python 3.12+ and Node 20+.

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py create-user          # first account = admin: choose a password, scan the QR code
python -m pytest                      # backend tests
(cd frontend && npm ci && npx playwright install chromium && npm run test:e2e)   # browser tests (own throwaway server)

# two terminals:
fastapi dev main.py                   # API on http://127.0.0.1:8000 (docs at /docs)
cd frontend && npm install && npm run dev   # app on http://localhost:5173
```

The session cookie is `Secure`, so sign in over `https://` or `http://localhost` (browsers allow it there).

## Deploy

1. `sudo BIND=127.0.0.1 PORT=8110 BASE_PATH= bash deploy/install.sh`: system user `expense-tracker` (no login, no
   sudo), `/opt/expense-tracker` (read-only code), `/var/lib/expense-tracker` (data), `/etc/expense-tracker` (config),
   sandboxed systemd service. Options are in the script header.
2. `bash deploy/deploy.sh`: runs the tests, builds the frontend, copies the code to `/opt`, updates the venv,
   restarts and health-checks, rolling back to the previous version if it doesn't come up. Run it for every change.
3. Create the admin: `bash deploy/manage.sh create-user` (choose a password, scan the QR code).
4. Give it a public HTTPS address, either:
   - **its own host** (recommended: no other site shares its origin): the Tailscale sidecar in
     [`deploy/tailscale/`](deploy/tailscale/) publishes it with Funnel at `https://<name>.<tailnet>.ts.net/`; or
   - **a path on an existing site** behind a reverse proxy (install with `BASE_PATH=/expenses`); a Caddy example is in
     [`deploy/expenses.caddy`](deploy/expenses.caddy).

Accounts on the server: `bash deploy/manage.sh create-user | reset-password <user> | reset-2fa <user> | sign-out-all | unlock`.

### Backups

After `install.sh`, `bash deploy/backup-setup.sh` sets up a nightly encrypted backup (systemd timer, 03:30): a consistent SQLite snapshot,
integrity-checked, compressed with zstd and encrypted with gpg (AES-256) using a passphrase only you keep. It keeps 14
days locally and uploads to Nextcloud over WebDAV (a rolling file per weekday plus one per month), from where the
Nextcloud desktop app can sync it to another computer. Restore: `bash deploy/restore.sh <backup file> <new.db>`.

## Project layout

```
main.py          builds the app: middleware, routers, migrations, the built frontend
app/             db (migrations), config, security (auth guard, headers), models, common helpers,
                 web (serves frontend/dist), routers/ (one file per area of the API)
auth.py          password hashing, TOTP, sessions, lockout, audit log
rates.py         live USD/IQD rate (cached), currency conversion
manage.py        account tools for the server
tests/           pytest suite
frontend/src/    React app (pages/, components/, api.ts = every API call)
deploy/          systemd template, install script, Caddy snippet
```
