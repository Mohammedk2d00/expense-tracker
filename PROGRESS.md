# Progress

Update at the end of every session. Features are defined in the Notion PRD (see `CLAUDE.md`).

## Feature status (deadline 2026-12-05)

| # | Feature | Status |
|---|---------|--------|
| F1 | Validation, 404s, tests | Code written (Windows session, 2026-11-26), **not reviewed or committed**; pytest not installed on the Linux machine yet |
| F2 | Categories table | Not started |
| F3 | Filter and search | Not started |
| F4 | Monthly summary | Not started |
| F5 | Budgets | Not started |
| F6 | JSON API and charts | Not started |
| F7 | Styling and layout | Not started |
| F8 | Deployment | Not started |

## Next step
1. `pip install -r requirements.txt`, run `python -m pytest`.
2. Owner reviews the F1 changes (validation model `ExpenseIn`, 404s, `DB_PATH`, `run_migrations()`, tests).
3. Commit F1. Then F2.

## Open questions
- Where the project lives and how machines share it (home server setup in progress, 2026-11-27).
- PRD section 11: host for F8; CSS framework for F7.

## Session log
- **2026-11-22 to 11-25 (Linux):** learned by hand: routes, Jinja2, forms, git, SQL CRUD, sqlite3, full CRUD in the app,
  `get_conn()` helper, transactions (concept). Owner switched to "Claude writes, owner architects/reviews" on 11-25.
- **2026-11-25 (Linux):** migrations list with `PRAGMA user_version` + index on `spent_on` (uncommitted, part of the F1 diff).
- **2026-11-26 (Windows):** PRD written in Notion. F1 code: `ExpenseIn`, 404s, `DB_PATH`, tests, `requirements.txt`.
- **2026-11-27 (Linux):** added `CLAUDE.md` and `PROGRESS.md` so every machine and session shares the same rules and status.
  Decision: Notion PRD replaces the earlier Linux-only milestone plan; the AI CFO is the separate "Maria" project.
