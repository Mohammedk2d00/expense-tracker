# Expense Tracker: instructions for Claude

Read this and `PROGRESS.md` at the start of every session, on any machine.

## Source of truth
- Features, scope, schedule and data model: the Notion page **"Expense Tracker — PRD"**
  ((private Notion page)). Don't restate it here; read it when a feature is discussed.
- Where we are: `PROGRESS.md`. Update it at the end of every session (status, session log, next step).

## How we work
- The owner is the **architect and reviewer**. Claude writes all the code.
- **Before editing any project file:** explain what will change, why, and the trade-offs, then wait for approval.
  Reading files and testing on copies need no approval.
- Explain every technology and piece of code in plain English. Define new terms the first time they appear.
- Treat the owner as a true beginner in every explanation: assume they have never met the idea before.
  Start with the problem it solves, give an everyday comparison, then show the code line by line.
- Real design choices: lay out the options with a recommendation; the owner decides.
- After a change: show what changed, how it was tested, and anything the owner must know.
- Session routine: short quiz on the previous session at the start, short quiz on today's work at the end
  (the owner may skip). Then update `PROGRESS.md`.

## Project facts
- Stack: FastAPI, SQLite (plain `sqlite3`, no ORM), Jinja2 templates, pytest. Python venv in `.venv/`.
- `main.py`: the whole app (DB helper, migrations, `ExpenseIn` validation model, routes).
- `templets/` (spelling is intentional, keep it): `index.html`, `edit.html`.
- `tests/`: pytest suite; `conftest.py` gives each test a fresh temporary database.
- `cheatsheet.md`: the owner's syntax reference. Keep the owner's "My notes" section untouched.
- The owner's code comments are theirs: never delete or reword them unless asked.

Run:
```bash
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
fastapi dev main.py                  # http://127.0.0.1:8000/expenses
python -m pytest
```

## Safety rules
- Tests must never touch `tracker.db` (the real data). `DB_PATH` env var picks the database file.
- Back up `tracker.db` before any migration that changes existing data, and test it on a copy first.
- Schema changes go in as **new entries at the end of `MIGRATIONS`**. Never edit or remove an old migration.
- User input reaches SQL only through `?` placeholders.
- One git commit per working feature. `*.db` and `.venv/` are git-ignored.
