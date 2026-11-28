# tools that python can use, and they dont exist by default in python
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi import Request
from fastapi.templating import Jinja2Templates
from fastapi import Form, Query
from fastapi.responses import RedirectResponse, PlainTextResponse
from fastapi import HTTPException
from pydantic import BaseModel, Field
from datetime import date
from typing import Annotated
import sqlite3
from contextlib import closing
import os

# which database file to use. Tests and the deployed app set DB_PATH to their own file;
# when it is not set, we use tracker.db like before.
DB_PATH = os.environ.get("DB_PATH", "tracker.db")


# connect the database to the python app.
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    # SQLite ignores foreign keys unless every connection turns them on
    conn.execute("PRAGMA foreign_keys = ON")
    return conn 

# create the web app. everytime fast api runs, it search for this variable, and it can create also other routes using it.
app = FastAPI()


# Migrations: every change to the database structure, in order. Never edit or remove an old one;
# only add new ones at the end. The database remembers how many have run (PRAGMA user_version),
# so on every start only the new ones run, and existing data is kept.
MIGRATIONS = [
    # 1: Create a table with 5 columns with each has its own rules.
    """
    CREATE TABLE IF NOT EXISTS expenses(
    id INTEGER PRIMARY KEY ,
    title TEXT NOT NULL,
    price FLOAT NOT NULL,
    category TEXT NOT NULL,
    spent_on TEXT NOT NULL)
    """,
    # 2: index on the date: the list page sorts by date, and monthly reports will filter by it
    "CREATE INDEX IF NOT EXISTS idx_expenses_spent_on ON expenses(spent_on)",
    # 3-9 (F2): move categories into their own table. SQLite cannot add a NOT NULL foreign key
    # to a table that has rows, so we rebuild expenses: new table, copy rows, drop old, rename.
    # NOCASE: "Food" and "food" are the same category.
    "CREATE TABLE categories(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE)",
    "INSERT OR IGNORE INTO categories(name) SELECT DISTINCT TRIM(category) FROM expenses",
    """
    CREATE TABLE expenses_new(
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    price REAL NOT NULL,
    category_id INTEGER NOT NULL REFERENCES categories(id),
    spent_on TEXT NOT NULL)
    """,
    """
    INSERT INTO expenses_new(id, title, price, category_id, spent_on)
    SELECT e.id, e.title, e.price, c.id, e.spent_on
    FROM expenses e JOIN categories c ON c.name = TRIM(e.category)
    """,
    "DROP TABLE expenses",
    "ALTER TABLE expenses_new RENAME TO expenses",
    "CREATE INDEX idx_expenses_spent_on ON expenses(spent_on)",
    # 10 (F5): one monthly limit per category; deleting a category deletes its budget too (CASCADE)
    """
    CREATE TABLE budgets(
    id INTEGER PRIMARY KEY,
    category_id INTEGER NOT NULL UNIQUE REFERENCES categories(id) ON DELETE CASCADE,
    monthly_limit REAL NOT NULL)
    """,
]

# in a function so tests can run the migrations again on a fresh test database.
def run_migrations():
    conn = get_conn()
    done = conn.execute("PRAGMA user_version").fetchone()[0]
    for number, sql in enumerate(MIGRATIONS[done:], start=done + 1):
        conn.execute(sql)
        conn.execute(f"PRAGMA user_version = {number}")  # number comes from our own list, not from a user
    # commits for the database, if we dont do it, the data will not be attached to the database.
    conn.commit()
    #close the connection between database and python app
    conn.close()


run_migrations()


# The rules for one expense, written once and used by the add and edit routes (and later by the JSON API).
# FastAPI checks every submitted form against these rules before our function runs;
# if any rule fails, it answers 422 with the reason and our code never sees the bad data.
class ExpenseIn(BaseModel):
    title: str = Field(max_length=100, pattern=r"\S")    # \S = must contain at least one non-space character
    price: float = Field(gt=0, allow_inf_nan=False)       # greater than 0; rejects "inf" and "nan"
    category_id: int
    spent_on: date                                        # must be a real YYYY-MM-DD date (2026-02-30 fails)


#creates templet engine and tells which folder holds the html file.
templets = Jinja2Templates(directory="templets")


# One place for every database rule break: duplicate category name, unknown category_id,
# deleting a category that still has expenses. Answer 409 (conflict) instead of crashing with 500.
@app.exception_handler(sqlite3.IntegrityError)
def integrity_error(request: Request, exc: sqlite3.IntegrityError):
    return PlainTextResponse(f"Not saved: {exc}", status_code=409)


def get_categories(conn):
    return conn.execute("SELECT * FROM categories ORDER BY name").fetchall()

# it tells the app to fill the index.html with data from expenses and send back the html and this happen when the broweser send a GET request
# Optional filters from the URL, e.g. /expenses?category=1&from=2026-11-01&to=2026-11-30&q=pizza
# Empty values (a blank field in the filter form) mean "no filter". "from" is a Python keyword, hence the alias.
@app.get("/expenses", response_class=HTMLResponse)
def home(request: Request, category: str = "", from_: Annotated[str, Query(alias="from")] = "",
         to: str = "", q: str = ""):
    # each condition is our own fixed text; user values only go in through ? placeholders
    where, params = [], []
    if category:
        where.append("e.category_id = ?"); params.append(category)
    if from_:
        where.append("e.spent_on >= ?"); params.append(from_)  # YYYY-MM-DD text sorts like a date
    if to:
        where.append("e.spent_on <= ?"); params.append(to)
    if q:
        where.append("e.title LIKE ?"); params.append(f"%{q}%")  # LIKE ignores upper/lower case
    sql = "SELECT e.*, c.name AS category FROM expenses e JOIN categories c ON c.id = e.category_id"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY e.spent_on DESC"
    conn = get_conn()
    rows = conn.execute(sql, params).fetchall()
    categories = get_categories(conn)
    conn.close()
    filters = {"category": category, "from": from_, "to": to, "q": q}
    return templets.TemplateResponse(request, "index.html",
                                     {"expenses": rows, "categories": categories, "filters": filters})

# Monthly summary: total and per-category totals for one month, e.g. /reports?month=2026-11 (default: this month).
@app.get("/reports", response_class=HTMLResponse)
def reports(request: Request, month: Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")] = None):
    if month is None:
        month = date.today().strftime("%Y-%m")
    year, m = int(month[:4]), int(month[5:])
    prev_month = f"{year - (m == 1)}-{(m - 2) % 12 + 1:02d}"
    next_month = f"{year + (m == 12)}-{m % 12 + 1:02d}"
    conn = get_conn()
    # every category that has spending this month or a budget; a date range (not LIKE '2026-11%')
    # so SQLite can use the index on spent_on
    rows = conn.execute("""
        SELECT c.name, COALESCE(s.n, 0) AS n, COALESCE(s.total, 0) AS total, b.monthly_limit
        FROM categories c
        LEFT JOIN (SELECT category_id, COUNT(*) AS n, ROUND(SUM(price), 2) AS total FROM expenses
                   WHERE spent_on >= ? AND spent_on < ? GROUP BY category_id) s ON s.category_id = c.id
        LEFT JOIN budgets b ON b.category_id = c.id
        WHERE s.total IS NOT NULL OR b.monthly_limit IS NOT NULL
        ORDER BY total DESC, c.name""", (f"{month}-01", f"{next_month}-01")).fetchall()
    conn.close()
    total = round(sum(r["total"] for r in rows), 2)
    return templets.TemplateResponse(request, "reports.html", {
        "month": month, "prev_month": prev_month, "next_month": next_month, "rows": rows, "total": total})

#return a fixed html page about the idea of the app
@app.get("/about", response_class=HTMLResponse)
def about():
    return  "<h1>About</h1><p>This app tracks my spending.</p>"

# this function takes an input form the user and add it into the Database.
# Annotated[ExpenseIn, Form()] = "build an ExpenseIn from the form fields with the same names".
@app.post("/expenses/add")
def add_expense(expense: Annotated[ExpenseIn, Form()]):
    # closing() closes the connection even when the database refuses the change
    with closing(get_conn()) as conn:
        conn.execute("INSERT INTO expenses (title, price, category_id, spent_on) VALUES (?, ?, ?, ?)",
                     (expense.title, expense.price, expense.category_id, expense.spent_on.isoformat()))
        conn.commit()
    return RedirectResponse("/expenses", status_code=303)

@app.post("/expenses/{expense_id}/delete")
def delete_expenses(expense_id: int):
    # closing() closes the connection even when the database refuses the change
    with closing(get_conn()) as conn:
        cursor = conn.execute("DELETE FROM expenses WHERE id = ?",(expense_id, ))
        conn.commit()
    # rowcount = how many rows the DELETE removed; 0 means that id did not exist
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Expense not found")
    return RedirectResponse("/expenses", status_code=303)

@app.get("/expenses/{expense_id}/edit")
def edit_page(request: Request, expense_id: int):
    conn = get_conn()
    row = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id, )).fetchone()
    categories = get_categories(conn)
    conn.close()
    # fetchone() gives None when no row matches
    if row is None:
        raise HTTPException(status_code=404, detail="Expense not found")
    return templets.TemplateResponse(request, "edit.html", {"expense": row, "categories": categories})

@app.post("/expenses/{expense_id}/edit")
def save_edited_expense(expense_id: int, expense: Annotated[ExpenseIn, Form()]):
    # closing() closes the connection even when the database refuses the change
    with closing(get_conn()) as conn:
        cursor = conn.execute("UPDATE expenses SET title = ?, price = ?, category_id = ?, spent_on = ? WHERE id = ?",
                              (expense.title, expense.price, expense.category_id, expense.spent_on.isoformat(), expense_id))
        conn.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Expense not found")
    return RedirectResponse("/expenses", status_code=303)


@app.post("/categories/add")
def add_category(name: Annotated[str, Form(max_length=50, pattern=r"\S")]):
    # closing() closes the connection even when the database refuses the change
    with closing(get_conn()) as conn:
        conn.execute("INSERT INTO categories (name) VALUES (?)", (name.strip(),))
        conn.commit()
    return RedirectResponse("/expenses", status_code=303)


# the foreign key refuses the delete while expenses still use the category (409 via integrity_error)
@app.post("/categories/{category_id}/delete")
def delete_category(category_id: int):
    # closing() closes the connection even when the database refuses the change
    with closing(get_conn()) as conn:
        cursor = conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
        conn.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Category not found")
    return RedirectResponse("/expenses", status_code=303)


@app.get("/budgets", response_class=HTMLResponse)
def budgets_page(request: Request):
    conn = get_conn()
    rows = conn.execute("""SELECT c.id, c.name, b.monthly_limit FROM categories c
                           LEFT JOIN budgets b ON b.category_id = c.id ORDER BY c.name""").fetchall()
    conn.close()
    return templets.TemplateResponse(request, "budgets.html", {"rows": rows})


# set or change a category's limit; a blank limit removes the budget
@app.post("/budgets/{category_id}")
def save_budget(category_id: int,
                monthly_limit: Annotated[float | None, Form(gt=0, allow_inf_nan=False)] = None):
    with closing(get_conn()) as conn:
        if monthly_limit is None:
            conn.execute("DELETE FROM budgets WHERE category_id = ?", (category_id,))
        else:
            conn.execute("""INSERT INTO budgets (category_id, monthly_limit) VALUES (?, ?)
                            ON CONFLICT(category_id) DO UPDATE SET monthly_limit = excluded.monthly_limit""",
                         (category_id, monthly_limit))
        conn.commit()
    return RedirectResponse("/budgets", status_code=303)
