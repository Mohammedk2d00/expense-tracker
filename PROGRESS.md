# Progress

Update at the end of every session. Features are defined in the Notion PRD (see `CLAUDE.md`).

## Feature status (deadline 2026-12-05)

| # | Feature | Status |
|---|---------|--------|
| F1 | Validation, 404s, tests | Done, committed 2026-11-28 |
| F2 | Categories table | Done, committed 2026-11-28 |
| F3 | Filter and search | Done, committed 2026-11-28 |
| F4 | Monthly summary | Done, committed 2026-11-28 |
| F5 | Budgets | Done, committed 2026-11-28 |
| F6 | JSON API and charts | Done, committed 2026-11-28 |
| F7 | React frontend (replaces Jinja pages + styling) | Done, committed 2026-11-28 |
| F7b | Income + dashboard redesign (dark, lime accent) | Done, committed 2026-11-28 |
| F10 | Login (password + 2FA) | Done, committed 2026-11-28 |
| F11 | More people: admin-created accounts, private data each, 2FA optional (required for admin) | Done, live 2026-11-29 |
| F12 | USD + IQD, live rate, own rate, savings categories, goals | Done, live 2026-11-29 |
| F8 | Deployment | Done: live on the home server since 2026-11-29 (details in `CLAUDE.local.md`), README, pinned versions |

## Next step
Improvements from `improvement.md`, one at a time: next is #4, splitting one expense across categories. Everything in the PRD is done. Owner: Nextcloud desktop client on Windows. Note: commit 26be3ec (pushed) mentions the
system username path once; scrub with a history rewrite + force push only if the owner wants it.

## Open questions
- Where the project lives and how machines share it (home server setup in progress, 2026-11-27).
- PRD section 11: host for F8.

## Session log
- **2026-11-22 to 11-25 (Linux):** learned by hand: routes, Jinja2, forms, git, SQL CRUD, sqlite3, full CRUD in the app,
  `get_conn()` helper, transactions (concept). Owner switched to "Claude writes, owner architects/reviews" on 11-25.
- **2026-11-25 (Linux):** migrations list with `PRAGMA user_version` + index on `spent_on` (uncommitted, part of the F1 diff).
- **2026-11-26 (Windows):** PRD written in Notion. F1 code: `ExpenseIn`, 404s, `DB_PATH`, tests, `requirements.txt`.
- **2026-11-27 (Linux):** added `CLAUDE.md` and `PROGRESS.md` so every machine and session shares the same rules and status.
  Decision: Notion PRD replaces the earlier Linux-only milestone plan; the AI CFO is the separate "Maria" project.
- **2026-11-28 (Linux):** committed F1. Plan changed: finish fast, learning no longer a goal (`CLAUDE.md` updated).
  F2 built: `categories` table (name UNIQUE, case-insensitive), expenses rebuilt with `category_id` foreign key
  (migrations 3-9), `PRAGMA foreign_keys = ON` in `get_conn()`, dropdowns, add/delete category, `IntegrityError` -> 409.
  Write routes use `closing()` so a refused change can't leave the DB locked. Real `tracker.db` migrated;
  backup in `tracker.backup-2026-11-28.db`.
- **2026-11-28 (Linux):** F3 built: `/expenses` filters `category` (category id), `from`, `to`, `q` (title LIKE),
  combined with AND via `?` placeholders; filter form on the list page; blank fields mean no filter.
- **2026-11-28 (Linux):** F4 built: `GET /reports?month=YYYY-MM` (default this month, 422 on bad month),
  `templets/reports.html` with total, per-category GROUP BY table, prev/next month links; link from the list page.
- **2026-11-28 (Linux):** F5 built: `budgets` table (migration 10, `ON DELETE CASCADE` so deleting a category
  drops its budget), `GET /budgets` page, `POST /budgets/{category_id}` (upsert; blank limit removes it).
  Report lists every category with spending or a budget, shows the limit and flags "Over budget". Real DB at version 10.
- **2026-11-28 (Linux):** F6 built: `/api/expenses` (GET list with F3 filters, GET one, POST 201, PUT, DELETE 204),
  `/api/reports/monthly`; Pydantic `ExpenseOut`, `MonthlyReport`. Shared helpers `expense_filters` (Depends),
  `query_expenses`, `monthly_report`, `shift_month`. 409 errors are now JSON. Reports page draws a doughnut
  (by category) and a bar chart (last 6 months) with Chart.js via `fetch`; checked in headless Firefox.
- **2026-11-28 (Linux):** owner chose React now (TypeScript, Pico.css, served by FastAPI) over Jinja + Pico.
  Added `/api/categories` and `/api/budgets`; removed all HTML routes and `templets/`; tests rewritten against the API
  (27). `frontend/`: Vite + React 19 + React Router + react-chartjs-2. Checked end to end in headless Chromium
  (add/edit/delete, filters in URL survive refresh, errors shown, over-budget flag, charts, phone width).
- **2026-11-28 (Linux):** owner found the Pico UI weak and shared 5 dashboard samples.
  Chose dark + lime accent, own CSS (no framework), and an income side stored in a separate `incomes` table
  (migrations 11-12, `/api/incomes` CRUD, report gains `income`, `saved`, `prev_total`, `category_id`; 31 tests).
  New frontend: Dashboard (saved/income/spent/budget-left cards, donut, income-vs-spending bars, budget bars,
  recent transactions), Ledger page for Expenses and Income with add/edit modal and category pills, budget cards,
  category chips, bottom tab bar on phones. Old Reports page folded into the Dashboard (`/reports` redirects to `/`).
- **2026-11-28 (Linux):** animations, CSS only (no library): intro splash once per session, page entrance stagger,
  sliding tab indicator, count-up numbers, donut sweep and staggered bars, budget bars grow, dialog pop in/out,
  rows slide in / flash when added or edited / slide out on delete, category chips pop, toasts, loading shimmer.
  All switched off under the system "reduce motion" setting. Deletes now ask for confirmation.
- **2026-11-28/29 (Linux):** login. Owner-only account (no sign-up page), scrypt password hash, TOTP 2FA required,
  random session token in an HttpOnly/Secure/SameSite=Strict cookie (DB stores only its SHA-256; idle 24 h,
  max 7 days), lockout with growing waits after 3 failures, generic errors, replay-proof codes, Origin check,
  CSP and other headers, no-store on /api, docs off in production, audit log on a new Settings page
  (change password, sign out / sign out everywhere). Deploy: systemd unit (sandboxed, data in
  ~/.local/share/expense-tracker), Caddy route `/expenses`, ufw rule for 8110. 51 pytest tests; browser tests pass at
  `/` and behind a prefix-stripping proxy at `/expenses/`.
- **2026-11-29 (Linux):** deployed (service installed, owner account created, works on laptop and phone).
  Then multi-user: admin creates accounts on Settings (People card: add, reset password, turn off 2FA, delete);
  each person's categories/expenses/income/budgets/activity are private (`user_id` everywhere, migrations 17-34,
  categories unique per person); 2FA optional (QR set-up in Settings), required for the admin; lockout per username.
  `run_migrations` now one transaction with FK off + `foreign_key_check`. 63 pytest tests (incl. cross-user access
  checks); browser test of add-person / password-only sign-in / 2FA set-up passed. Live DB migrated to version 34
  (backup: `~/.local/share/expense-tracker/tracker.backup-2026-11-29-pre-multiuser.db`).
- **2026-11-29 (Linux):** two currencies. Each expense/income is USD or IQD and stores the day's rate; each person picks a
  main currency (Settings) for totals/charts/budgets and may set an own rate (e.g. market) instead of the live official
  one (`rates.py`: Frankfurter CBI, fallback ExchangeRate-API, cached hourly; no free source has the Baghdad market rate).
  Savings categories count as "Put aside"; dashboard cards Left / Income / Spent / Put aside; new Goals page (goal tracks a
  savings category, any currency mix converted). Budgets can be set in either currency. Migrations 35-44, 75 pytest tests,
  browser tests pass (IQD flow + USD regression). Live DB at version 44
  (backup: `~/.local/share/expense-tracker/tracker.backup-2026-11-29-pre-currency.db`).
- **2026-11-29 (Linux):** going public. Server details moved to git-ignored `CLAUDE.local.md`; deploy files are now
  templates (`deploy/expense-tracker.service.in` + `install.sh` with BIND/PORT/BASE_PATH/ALLOW_FROM); stronger systemd
  sandbox (+MemoryMax 1G, syscall filter); scrypt capped at 2 concurrent hashes (memory-flood guard); pinned
  `requirements.txt` (pip-audit and npm audit: 0 known vulnerabilities); CI (pytest + build + npm audit, actions pinned
  to SHAs, read-only token), Dependabot, SECURITY.md, README with screenshots; phone layout fixes for long IQD amounts
  and 6 tabs; rates shown with 2 decimals. Git history scrubbed of hostname/paths/emails before the first push.
- **2026-11-29 (Linux):** improvement 1/6, money as whole minor units: `price_minor`, `amount_minor`, `limit_minor`,
  `target_minor` (cents for USD, dinars for IQD; migrations 45-56 drop the REAL columns). API still speaks normal
  amounts (exact `Decimal` in, too many decimals -> 422). Same-currency sums exact; conversions rounded once.
  79 tests; live totals checked identical before/after on a copy (26 figure sets). Backup: `...pre-minor-units.db`.
- **2026-11-29 (Linux):** improvement 2/6, backups: `deploy/backup.sh` (SQLite online backup + integrity check, zstd,
  gpg AES-256, 14 days local, Nextcloud WebDAV weekday + monthly files), `restore.sh`, `backup-setup.sh` (asks for the
  Nextcloud app password, makes the passphrase, installs the 03:30 timer). Tested: identical restore, wrong passphrase
  refused, upload against a fake WebDAV server, run under the systemd sandbox. Set up by the owner on 2026-11-29;
  first run verified (sandboxed service OK, file in Nextcloud, downloaded + decrypted = live data). **Still to do:
  Nextcloud desktop client on the Windows PC.**
- **2026-11-29 (Linux):** improvement 3/6, own origin: Tailscale sidecar (`deploy/tailscale/`: compose + serve.json +
  up.sh; non-root, no caps, read-only, 256 MB; joined with a one-time auth key, then deleted) gives the app its own
  Funnel host. App now at the root (`BASE_PATH` empty) with a `__Host-session` cookie; 1 MB body limit moved into the app;
  old path-prefix address redirects. Verified through the public Funnel relay in a real browser (sign-in screen, Origin
  check, redirect, no CSP errors). 80 tests. Everyone had to sign in again (cookie renamed).
- **2026-11-29 (Linux):** improvement 4/6, quick wins: SQLite WAL + synchronous=NORMAL; indexes on expenses(category_id)
  and auth_events(user_id, id) (migrations 57-58); gzip for the page and its files only (never /api: BREACH);
  `assets/*` cached for a year (hashed names), page `no-cache`. JS over the wire 483 KB -> 154 KB, CSS 14 -> 3.8 KB.
  84 tests; live DB at version 58 in WAL mode; backup verified after the switch.
- **2026-11-29 (Linux):** improvement 5/6, paging: `/api/expenses` and `/api/incomes` take `limit` (newest first; no
  limit = all), new `/api/expenses/summary` + `/api/incomes/summary` (count + total in main currency for the filters),
  new `/api/reports/trend?month=&months=` (2 grouped queries). Ledger shows 50 + "Load more", header from the summary;
  dashboard chart 1 request instead of 6; recent list `limit=6`. 88 tests; browser tests (paging, full app, IQD) pass.
- **2026-11-29 (Linux):** improvement 6/6, structure: `main.py` (1,206 lines) split into the `app/` package (db, config,
  security, models, common, web, 9 routers); `main.py` is 23 lines of wiring. Moved by a script that kept every piece
  and all 114 comments verbatim; tests point at `app.db`; `manage.py` runs migrations itself. 88 tests + browser
  regression (21 + 9 checks) pass; live restarted. All 6 improvements done.
- **2026-11-29 (Linux):** extras: background rate refresh; CSV export (UTF-8 BOM, formula-injection guard); admin
  "sudo mode" (fresh code, 5 min per session, migration 59); dedicated system user `expense-tracker` with code in
  /opt (read-only), data in /var/lib, config in /etc; `deploy/install.sh` (one-time), `deploy/deploy.sh` (test, build,
  ship, venv, restart, health check, rollback), `deploy/manage.sh`. Live migrated: service and backups run as the new
  user; it can't write its code, read the owner's home folder or use sudo. 95 tests.
- **2026-11-29 (Linux):** extra 5: browser tests in the repo (`frontend/e2e/`, @playwright/test): sign-in + sudo mode +
  sign-out, everyday use, two currencies + goals, paging + one trend request + CSV export; CI job `e2e`.
  All optional extras done.
- **2026-11-30 (Linux):** whole-repo audit, 7 fixes, one commit each, 98 tests pass: sign-in attempts counted before
  the password check (parallel guesses skipped the lockout); activity log capped per person, not globally; sign-in
  flood answers 503 after 2 s instead of tying up server threads; `deploy.sh` snapshots the DB before restart and
  restores it on rollback; fallback rate saved when no rate source answers on first start; monthly report closes its
  connection; `requirements.txt` trimmed from 63 to 39 packages (same versions). Deployed. Phones: one-line forms
  (new category, budget, own rate) give the text box its own line (it was 30px wide). `improvement.md` started from a
  look at EveryDollar/DollarWise/YNAB/Monarch; #1 repeating entries shipped (migrations 60-61, Repeating page, Due soon
  on the dashboard, tap to add, monthly only); top tabs icon-only between 721 and 1100 px. 108 tests. Local Playwright
  can't start (missing libnss3 on this server); browser checks done through the Playwright MCP browser, CI runs e2e.
  #2 monthly plan shipped (migrations 62-63, `/api/plan`, card on Budgets). One-line form text boxes now keep at least
  140px at every width (the budget limit box was ~35px on desktop). 114 tests.
  Speed: pages keep their last data in memory (`useLoad` cache, cleared on sign-in/out) and refresh it in the
  background; the Dashboard's cards load in parallel instead of waiting for the monthly report. Measured with 200 ms
  latency + 4x slower CPU: first dashboard 1.9 s -> 1.4 s, returning to a page 0.3-0.4 s -> mostly under 0.2 s.
  Funnel traffic goes through Tailscale's Frankfurt relay (~200 ms per request), which the app can't change.
  #3 spending alerts shipped (`/api/reports/alerts`, Heads up card on the dashboard). 122 tests.
- **2026-12-01 (Linux):** owner feedback: leftover now carries over. Monthly report has `carried` (all income before
  the month - all expenses before it, spending and savings) and `left` includes it; dashboard Left card shows
  "+X from last month" and its % chip stays this month only. Browser tab icon was Vite's default: now the lime
  wallet mark used inside the app. 123 tests.
- **2026-12-01 (Linux):** offline adds (owner chose "save nothing": no money data on the device). `public/sw.js`
  caches only the app's files (network first, never /api), so the app opens offline. Expenses/income added without a
  connection wait in `outbox.ts` (localStorage per person), count in Left/Spent/Income and the recent list at once,
  show "Waiting to sync", and are sent on reconnect (and every 30 s while waiting); refused ones are dropped with a
  toast. Category names + name/currency kept for an offline cold start; all wiped on sign-out (warns if unsent).
  Offline entries get the exchange rate of the day they sync. `e2e/offline.spec.ts` added; steps checked in the
  Playwright MCP browser (local Playwright still lacks libnss3). 123 tests.
- **2026-12-17 (Linux):** "CFO" via the owner's Claude subscription (no API key; a subscription may not power the
  app itself, so it's a claude.ai custom connector). `app/connector.py`: read-only MCP server at `POST /mcp`
  (`mcp` 2.3.0 added to requirements), 8 tools (monthly report, trend, alerts, budgets + plan, goals + repeating,
  settings, expenses, incomes) reusing the router functions. Bearer key made on Settings (admin only, fresh 2FA code),
  hash in `connector_keys` (migration 64), revocable, last-used shown, created/revoked in the activity log.
  /mcp: no-store, not gzipped, exempt from the Origin check (no cookie). Memory = a Claude Project + Claude's own
  memory. 126 tests. Settings card not seen in a browser (Playwright MCP browser missing on this server).
  Owner to do: claude.ai Settings > Privacy: training off; add the connector (URL + Bearer header); make a "CFO" Project.
- **2026-12-17 (Linux):** owner feedback 1/3, paid from savings: expenses get an optional `paid_from` (a savings
  category; migration 65). It counts as spending in its own category and is taken back out of that savings category
  that month (put aside can go negative), so Left drops once; `carried` skips it. Goals keep everything ever put in
  (owner's choice: Wayfinder is spent in steps). Form: "Paid from" select for spending categories; lists show
  "from Wayfinder". Offline queue and the Claude connector know it. 128 tests. Next: 2/3 unspent budget rolls over,
  3/3 month cycle starting on payday (salary 12th-17th).
- **2026-12-17 (Linux):** owner feedback 2/3, budget rollover: a "Roll over unspent money" switch per budget
  (migrations 66-67: `rollover_since`, `carried_minor`). Unspent budget adds to next month's; overspending carries
  nothing (owner's choice), so the carry never goes below 0. Changing the limit keeps what already rolled in and
  counts the new limit from this month. Report: `monthly_limit` includes `rolled_over` (alerts, dashboard and the
  connector use it); the plan still uses the plain limits. 130 tests (`test_rollover.py`). Known flaky old test:
  `test_lockout_is_per_person` fails about 1 run in 10 (2FA time window). Next: 3/3 month cycle starting on payday.
- **2026-12-17 (Linux):** owner feedback 3/3, the month starts on payday (owner's choice: the day the salary arrives,
  not a fixed day). `app/cycles.py`; migrations 68-70 (`is_salary` on incomes and repeating items, index). Income and
  repeating-income forms get a "Salary" checkbox; a repeating salary marks what it adds. Monthly report (+ `start`,
  `end`), carried, trend, alerts (pace by day of the cycle) and rollover all use cycles. Dashboard asks the server for
  the current month (no `?month=`) and shows "Dec 16 – Jan 15". Offline queue compares dates with start/end.
  134 tests (`test_cycles.py`). Owner to do: tick "Salary" on the Dec 16 SALARY income and on the SALARY repeating item.
- **2026-12-17 (Linux):** marked the owner's Dec 16 SALARY income and the SALARY repeating item as salary on the live
  DB (backup `backups/before-salary-mark-2026-12-17.db` first). Owner asked not to be signed out: sessions now end
  only after 90 days unused (was 1 day idle / 1 week max), no absolute limit; the cookie lasts 400 days and is renewed
  by `/api/auth/me` on every app start. Admin changes still need a fresh 2FA code. 134 tests.
