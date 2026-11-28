# Expense Tracker: instructions for Claude

Read this and `PROGRESS.md` at the start of every session, on any machine.

## Source of truth
- Features, scope, schedule and data model: the Notion page **"Expense Tracker — PRD"**
  ((private Notion page)). Don't restate it here; read it when a feature is discussed.
- Where we are: `PROGRESS.md`. Update it at the end of every session (status, session log, next step).

## How we work
Changed 2026-11-28: **finishing fast is the goal; learning is no longer a goal.**
- The owner is the **architect**. Claude writes all the code.
- Real design choices (data model, user-visible behaviour, stack): lay out the options briefly with a recommendation;
  the owner decides. Everything else: just build it, no approval needed per edit.
- No beginner explanations or quizzes. After a feature: short summary of what changed and how it was tested.
- Update `PROGRESS.md` at the end of every session.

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
