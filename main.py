# tools that python can use, and they dont exist by default in python
from fastapi import FastAPI
from fastapi import Request
from fastapi import Query, Depends, Response
from fastapi.responses import JSONResponse
from fastapi import HTTPException
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from pathlib import Path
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
    # 11-12: money coming in (salary, side jobs). Kept apart from expenses so their rules, categories
    # and budgets stay unchanged.
    """
    CREATE TABLE incomes(
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    amount REAL NOT NULL,
    received_on TEXT NOT NULL)
    """,
    "CREATE INDEX idx_incomes_received_on ON incomes(received_on)",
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


# The rules for one expense, written once and used by the create and update API routes.
# FastAPI checks every submitted body against these rules before our function runs;
# if any rule fails, it answers 422 with the reason and our code never sees the bad data.
class ExpenseIn(BaseModel):
    title: str = Field(max_length=100, pattern=r"\S")    # \S = must contain at least one non-space character
    price: float = Field(gt=0, allow_inf_nan=False)       # greater than 0; rejects "inf" and "nan"
    category_id: int
    spent_on: date                                        # must be a real YYYY-MM-DD date (2026-02-30 fails)


# What the JSON API sends back (F6). Separate from ExpenseIn so old rows never fail the input rules on the way out.
class ExpenseOut(BaseModel):
    id: int
    title: str
    price: float
    category_id: int
    category: str
    spent_on: date


class CategoryTotal(BaseModel):
    category_id: int
    name: str
    n: int
    total: float
    monthly_limit: float | None


class MonthlyReport(BaseModel):
    month: str
    prev_month: str
    next_month: str
    total: float           # spent this month
    prev_total: float      # spent the month before, for "vs last month"
    income: float
    saved: float           # income - total; negative means more went out than came in
    categories: list[CategoryTotal]


class IncomeIn(BaseModel):
    title: str = Field(max_length=100, pattern=r"\S")
    amount: float = Field(gt=0, allow_inf_nan=False)
    received_on: date


class IncomeOut(BaseModel):
    id: int
    title: str
    amount: float
    received_on: date


class CategoryIn(BaseModel):
    name: str = Field(max_length=50, pattern=r"\S")


class Category(BaseModel):
    id: int
    name: str


# monthly_limit null = remove the budget
class BudgetIn(BaseModel):
    monthly_limit: float | None = Field(default=None, gt=0, allow_inf_nan=False)


class Budget(BaseModel):
    category_id: int
    name: str
    monthly_limit: float | None


# One place for every database rule break: duplicate category name, unknown category_id,
# deleting a category that still has expenses. Answer 409 (conflict) instead of crashing with 500.
@app.exception_handler(sqlite3.IntegrityError)
def integrity_error(request: Request, exc: sqlite3.IntegrityError):
    return JSONResponse({"detail": f"Not saved: {exc}"}, status_code=409)



# Optional filters from the URL, e.g. /expenses?category=1&from=2026-11-01&to=2026-11-30&q=pizza
# Empty values (a blank field in the filter form) mean "no filter". "from" is a Python keyword, hence the alias.
# Used by GET /api/expenses through Depends.
def expense_filters(category: str = "", from_: Annotated[str, Query(alias="from")] = "", to: str = "", q: str = ""):
    return {"category": category, "from": from_, "to": to, "q": q}


def query_expenses(conn, filters, expense_id=None):
    # each condition is our own fixed text; user values only go in through ? placeholders
    where, params = [], []
    if expense_id is not None:
        where.append("e.id = ?"); params.append(expense_id)
    if filters.get("category"):
        where.append("e.category_id = ?"); params.append(filters["category"])
    if filters.get("from"):
        where.append("e.spent_on >= ?"); params.append(filters["from"])  # YYYY-MM-DD text sorts like a date
    if filters.get("to"):
        where.append("e.spent_on <= ?"); params.append(filters["to"])
    if filters.get("q"):
        where.append("e.title LIKE ?"); params.append(f"%{filters['q']}%")  # LIKE ignores upper/lower case
    sql = "SELECT e.*, c.name AS category FROM expenses e JOIN categories c ON c.id = e.category_id"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY e.spent_on DESC"
    return [dict(r) for r in conn.execute(sql, params)]


MonthParam = Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


def shift_month(month, n):
    """shift_month("2026-01", -1) == "2025-12"."""
    y, m = divmod(int(month[:4]) * 12 + int(month[5:]) - 1 + n, 12)
    return f"{y}-{m + 1:02d}"


def monthly_report(month):
    if month is None:
        month = date.today().strftime("%Y-%m")
    next_month = shift_month(month, 1)
    conn = get_conn()
    # every category that has spending this month or a budget; a date range (not LIKE '2026-11%')
    # so SQLite can use the index on spent_on
    rows = conn.execute("""
        SELECT c.id AS category_id, c.name, COALESCE(s.n, 0) AS n, COALESCE(s.total, 0) AS total, b.monthly_limit
        FROM categories c
        LEFT JOIN (SELECT category_id, COUNT(*) AS n, ROUND(SUM(price), 2) AS total FROM expenses
                   WHERE spent_on >= ? AND spent_on < ? GROUP BY category_id) s ON s.category_id = c.id
        LEFT JOIN budgets b ON b.category_id = c.id
        WHERE s.total IS NOT NULL OR b.monthly_limit IS NOT NULL
        ORDER BY total DESC, c.name""", (f"{month}-01", f"{next_month}-01")).fetchall()
    prev_month = shift_month(month, -1)
    prev_total = conn.execute("SELECT COALESCE(SUM(price), 0) FROM expenses WHERE spent_on >= ? AND spent_on < ?",
                              (f"{prev_month}-01", f"{month}-01")).fetchone()[0]
    income = conn.execute("SELECT COALESCE(SUM(amount), 0) FROM incomes WHERE received_on >= ? AND received_on < ?",
                          (f"{month}-01", f"{next_month}-01")).fetchone()[0]
    conn.close()
    categories = [dict(r) for r in rows]
    total = round(sum(c["total"] for c in categories), 2)
    return {"month": month, "prev_month": prev_month, "next_month": next_month,
            "total": total, "prev_total": round(prev_total, 2), "income": round(income, 2),
            "saved": round(income - total, 2), "categories": categories}


# ---------- JSON API: everything the React app (frontend/) uses; listed at /docs ----------

def get_expense_or_404(conn, expense_id):
    rows = query_expenses(conn, {}, expense_id)
    if not rows:
        raise HTTPException(status_code=404, detail="Expense not found")
    return rows[0]


@app.get("/api/expenses", response_model=list[ExpenseOut])
def api_list_expenses(filters: Annotated[dict, Depends(expense_filters)]):
    with closing(get_conn()) as conn:
        return query_expenses(conn, filters)


@app.get("/api/expenses/{expense_id}", response_model=ExpenseOut)
def api_get_expense(expense_id: int):
    with closing(get_conn()) as conn:
        return get_expense_or_404(conn, expense_id)


@app.post("/api/expenses", response_model=ExpenseOut, status_code=201)
def api_create_expense(expense: ExpenseIn):
    with closing(get_conn()) as conn:
        cursor = conn.execute("INSERT INTO expenses (title, price, category_id, spent_on) VALUES (?, ?, ?, ?)",
                              (expense.title, expense.price, expense.category_id, expense.spent_on.isoformat()))
        conn.commit()
        return get_expense_or_404(conn, cursor.lastrowid)


@app.put("/api/expenses/{expense_id}", response_model=ExpenseOut)
def api_update_expense(expense_id: int, expense: ExpenseIn):
    with closing(get_conn()) as conn:
        cursor = conn.execute("UPDATE expenses SET title = ?, price = ?, category_id = ?, spent_on = ? WHERE id = ?",
                              (expense.title, expense.price, expense.category_id, expense.spent_on.isoformat(), expense_id))
        conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Expense not found")
        return get_expense_or_404(conn, expense_id)


@app.delete("/api/expenses/{expense_id}", status_code=204)
def api_delete_expense(expense_id: int):
    with closing(get_conn()) as conn:
        cursor = conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
        conn.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Expense not found")
    return Response(status_code=204)


@app.get("/api/reports/monthly", response_model=MonthlyReport)
def api_monthly_report(month: MonthParam = None):
    return monthly_report(month)


@app.get("/api/categories", response_model=list[Category])
def api_list_categories():
    with closing(get_conn()) as conn:
        return [dict(r) for r in conn.execute("SELECT id, name FROM categories ORDER BY name")]


@app.post("/api/categories", response_model=Category, status_code=201)
def api_create_category(category: CategoryIn):
    with closing(get_conn()) as conn:
        try:
            cursor = conn.execute("INSERT INTO categories (name) VALUES (?)", (category.name.strip(),))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail=f"Category '{category.name.strip()}' already exists")
        conn.commit()
        return {"id": cursor.lastrowid, "name": category.name.strip()}


# the foreign key refuses the delete while expenses still use the category
@app.delete("/api/categories/{category_id}", status_code=204)
def api_delete_category(category_id: int):
    with closing(get_conn()) as conn:
        try:
            cursor = conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="This category still has expenses; delete or move them first")
        conn.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Category not found")
    return Response(status_code=204)


BUDGETS_SQL = """SELECT c.id AS category_id, c.name, b.monthly_limit FROM categories c
                 LEFT JOIN budgets b ON b.category_id = c.id"""


# every category with its limit (null when it has no budget)
@app.get("/api/budgets", response_model=list[Budget])
def api_list_budgets():
    with closing(get_conn()) as conn:
        return [dict(r) for r in conn.execute(BUDGETS_SQL + " ORDER BY c.name")]


@app.put("/api/budgets/{category_id}", response_model=Budget)
def api_set_budget(category_id: int, budget: BudgetIn):
    with closing(get_conn()) as conn:
        if conn.execute("SELECT 1 FROM categories WHERE id = ?", (category_id,)).fetchone() is None:
            raise HTTPException(status_code=404, detail="Category not found")
        if budget.monthly_limit is None:
            conn.execute("DELETE FROM budgets WHERE category_id = ?", (category_id,))
        else:
            conn.execute("""INSERT INTO budgets (category_id, monthly_limit) VALUES (?, ?)
                            ON CONFLICT(category_id) DO UPDATE SET monthly_limit = excluded.monthly_limit""",
                         (category_id, budget.monthly_limit))
        conn.commit()
        return dict(conn.execute(BUDGETS_SQL + " WHERE c.id = ?", (category_id,)).fetchone())


# ---------- income ----------

def income_filters(from_: Annotated[str, Query(alias="from")] = "", to: str = "", q: str = ""):
    return {"from": from_, "to": to, "q": q}


def query_incomes(conn, filters, income_id=None):
    # same pattern as query_expenses: fixed condition text, user values only through ? placeholders
    where, params = [], []
    if income_id is not None:
        where.append("id = ?"); params.append(income_id)
    if filters.get("from"):
        where.append("received_on >= ?"); params.append(filters["from"])
    if filters.get("to"):
        where.append("received_on <= ?"); params.append(filters["to"])
    if filters.get("q"):
        where.append("title LIKE ?"); params.append(f"%{filters['q']}%")
    sql = "SELECT * FROM incomes"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY received_on DESC, id DESC"
    return [dict(r) for r in conn.execute(sql, params)]


def get_income_or_404(conn, income_id):
    rows = query_incomes(conn, {}, income_id)
    if not rows:
        raise HTTPException(status_code=404, detail="Income not found")
    return rows[0]


@app.get("/api/incomes", response_model=list[IncomeOut])
def api_list_incomes(filters: Annotated[dict, Depends(income_filters)]):
    with closing(get_conn()) as conn:
        return query_incomes(conn, filters)


@app.get("/api/incomes/{income_id}", response_model=IncomeOut)
def api_get_income(income_id: int):
    with closing(get_conn()) as conn:
        return get_income_or_404(conn, income_id)


@app.post("/api/incomes", response_model=IncomeOut, status_code=201)
def api_create_income(income: IncomeIn):
    with closing(get_conn()) as conn:
        cursor = conn.execute("INSERT INTO incomes (title, amount, received_on) VALUES (?, ?, ?)",
                              (income.title, income.amount, income.received_on.isoformat()))
        conn.commit()
        return get_income_or_404(conn, cursor.lastrowid)


@app.put("/api/incomes/{income_id}", response_model=IncomeOut)
def api_update_income(income_id: int, income: IncomeIn):
    with closing(get_conn()) as conn:
        cursor = conn.execute("UPDATE incomes SET title = ?, amount = ?, received_on = ? WHERE id = ?",
                              (income.title, income.amount, income.received_on.isoformat(), income_id))
        conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Income not found")
        return get_income_or_404(conn, income_id)


@app.delete("/api/incomes/{income_id}", status_code=204)
def api_delete_income(income_id: int):
    with closing(get_conn()) as conn:
        cursor = conn.execute("DELETE FROM incomes WHERE id = ?", (income_id,))
        conn.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Income not found")
    return Response(status_code=204)


# ---------- React app: the built files from frontend/dist (run "npm run build" in frontend/) ----------

class SPAStaticFiles(StaticFiles):
    """Serves the built React app. Any other path that is not /api gets index.html,
    so a refresh on /reports or /expenses/3/edit still loads the app and React Router shows the page."""
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or path.startswith("api"):
                raise
            return await super().get_response("index.html", scope)


FRONTEND_DIST = Path(__file__).parent / "frontend" / "dist"
if FRONTEND_DIST.is_dir():  # tests run without a build; mounted last so /api and /docs win
    app.mount("/", SPAStaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
