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
from urllib.parse import urlsplit
import os
import segno
import auth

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


# ---------- login settings ----------
# BASE_PATH: where the app lives behind the proxy ("/expenses" in production, "" locally); the session cookie
# is limited to that path. DOCS=0 hides /docs and /openapi.json in production, so strangers can't map the API.
BASE_PATH = os.environ.get("BASE_PATH", "").rstrip("/")
DOCS = os.environ.get("DOCS", "1") != "0"
# __Secure- prefix: browsers refuse this cookie unless it is also marked Secure (HTTPS only)
SESSION_COOKIE = "__Secure-session"
PUBLIC_PATHS = {"/api/auth/login", "/api/auth/logout"}  # everything else under /api needs a signed-in user


def require_auth(request: Request):
    """Runs before every route (see FastAPI(dependencies=...) below), so a new route is protected by default."""
    if request.url.path in PUBLIC_PATHS:
        return
    with closing(get_conn()) as conn:
        user = auth.session_user(conn, request.cookies.get(SESSION_COOKIE))
    if user is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    request.state.user = user


def current_user(request: Request, _: None = Depends(require_auth)):
    return request.state.user


def require_admin(request: Request, _: None = Depends(require_auth)):
    if not request.state.user["is_admin"]:
        raise HTTPException(status_code=403, detail="Only the admin can do this")
    return request.state.user


CurrentUser = Annotated[sqlite3.Row, Depends(current_user)]
AdminUser = Annotated[sqlite3.Row, Depends(require_admin)]


# create the web app. everytime fast api runs, it search for this variable, and it can create also other routes using it.
app = FastAPI(dependencies=[Depends(require_auth)],
              docs_url="/docs" if DOCS else None, redoc_url=None, openapi_url="/openapi.json" if DOCS else None)


# Headers that tell the browser to lock the page down: only load our own scripts and styles, never show the app
# inside another site's frame, don't guess file types, don't leak the URL to other sites.
SECURITY_HEADERS = {
    "Content-Security-Policy": ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
                                "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
                                "frame-ancestors 'none'; form-action 'self'"),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    # Cross-site request forgery guard (on top of the SameSite=Strict cookie): a change sent from a page on
    # another site carries that site's Origin header, so refuse it.
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
        if origin and urlsplit(origin).hostname != urlsplit(f"//{host}").hostname:
            return JSONResponse({"detail": "Cross-site request blocked"}, status_code=403)
    response = await call_next(request)
    response.headers.update(SECURITY_HEADERS)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"  # money data never sits in a browser or proxy cache
    return response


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
    # 13-16: login. One owner account (created with manage.py), sessions stored as token hashes,
    # a failed-login counter for the lockout, and an audit trail of sign-ins.
    """
    CREATE TABLE users(
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    totp_secret TEXT NOT NULL,
    totp_last_step INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL)
    """,
    """
    CREATE TABLE sessions(
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL,
    last_seen INTEGER NOT NULL,
    user_agent TEXT)
    """,
    "CREATE TABLE login_throttle(id INTEGER PRIMARY KEY CHECK (id = 1), failures INTEGER NOT NULL, locked_until INTEGER NOT NULL)",
    "CREATE TABLE auth_events(id INTEGER PRIMARY KEY, at INTEGER NOT NULL, event TEXT NOT NULL, ip TEXT, user_agent TEXT)",
    # 17-34: more people. Each person owns their categories (and through them, budgets), expenses and income.
    # Everything that existed belongs to the first account (the owner, who becomes the admin).
    # 2FA becomes optional per person (admins must keep it); the lockout is counted per username.
    "ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0",
    "UPDATE users SET is_admin = 1 WHERE id = (SELECT MIN(id) FROM users)",
    "ALTER TABLE users ADD COLUMN totp_enabled INTEGER NOT NULL DEFAULT 1",
    "ALTER TABLE users ADD COLUMN totp_pending TEXT",  # a new 2FA secret waiting for its first code
    # categories: names were unique app-wide; now unique per person, so the table is rebuilt (run_migrations
    # switches foreign keys off while migrating, so dropping the old table doesn't touch expenses or budgets)
    """
    CREATE TABLE categories_new(
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL COLLATE NOCASE,
    UNIQUE(user_id, name))
    """,
    "INSERT INTO categories_new(id, user_id, name) SELECT id, (SELECT MIN(id) FROM users), name FROM categories",
    "DROP TABLE categories",
    "ALTER TABLE categories_new RENAME TO categories",
    # user_id can't be NOT NULL when added to tables that have rows; the app always sets it and filters by it
    "ALTER TABLE expenses ADD COLUMN user_id INTEGER REFERENCES users(id) ON DELETE CASCADE",
    "UPDATE expenses SET user_id = (SELECT MIN(id) FROM users)",
    "CREATE INDEX idx_expenses_user ON expenses(user_id, spent_on)",
    "ALTER TABLE incomes ADD COLUMN user_id INTEGER REFERENCES users(id) ON DELETE CASCADE",
    "UPDATE incomes SET user_id = (SELECT MIN(id) FROM users)",
    "CREATE INDEX idx_incomes_user ON incomes(user_id, received_on)",
    "ALTER TABLE auth_events ADD COLUMN user_id INTEGER",
    "UPDATE auth_events SET user_id = (SELECT MIN(id) FROM users)",
    "CREATE TABLE login_attempts(username TEXT PRIMARY KEY, failures INTEGER NOT NULL, locked_until INTEGER NOT NULL)",
    "DROP TABLE login_throttle",
]

# in a function so tests can run the migrations again on a fresh test database.
def run_migrations():
    conn = get_conn()
    # Table rebuilds (copy, drop, rename) need foreign keys off while they run; they are checked below instead.
    # BEGIN puts every pending migration in one transaction: they all apply, or none do.
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("BEGIN")
    done = conn.execute("PRAGMA user_version").fetchone()[0]
    for number, sql in enumerate(MIGRATIONS[done:], start=done + 1):
        conn.execute(sql)
        conn.execute(f"PRAGMA user_version = {number}")  # number comes from our own list, not from a user
    broken = conn.execute("PRAGMA foreign_key_check").fetchall()
    if broken:
        conn.rollback()
        conn.close()
        raise RuntimeError(f"Migration left rows pointing at missing rows, nothing was changed: {broken[:5]}")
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


def query_expenses(conn, user_id, filters, expense_id=None):
    # each condition is our own fixed text; user values only go in through ? placeholders.
    # The first condition is always the owner: nobody ever sees another person's rows.
    where, params = ["e.user_id = ?"], [user_id]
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
    sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY e.spent_on DESC"
    return [dict(r) for r in conn.execute(sql, params)]


MonthParam = Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


def shift_month(month, n):
    """shift_month("2026-01", -1) == "2025-12"."""
    y, m = divmod(int(month[:4]) * 12 + int(month[5:]) - 1 + n, 12)
    return f"{y}-{m + 1:02d}"


def monthly_report(month, user_id):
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
                   WHERE user_id = ? AND spent_on >= ? AND spent_on < ? GROUP BY category_id) s ON s.category_id = c.id
        LEFT JOIN budgets b ON b.category_id = c.id
        WHERE c.user_id = ? AND (s.total IS NOT NULL OR b.monthly_limit IS NOT NULL)
        ORDER BY total DESC, c.name""", (user_id, f"{month}-01", f"{next_month}-01", user_id)).fetchall()
    prev_month = shift_month(month, -1)
    prev_total = conn.execute("""SELECT COALESCE(SUM(price), 0) FROM expenses
                                 WHERE user_id = ? AND spent_on >= ? AND spent_on < ?""",
                              (user_id, f"{prev_month}-01", f"{month}-01")).fetchone()[0]
    income = conn.execute("""SELECT COALESCE(SUM(amount), 0) FROM incomes
                             WHERE user_id = ? AND received_on >= ? AND received_on < ?""",
                          (user_id, f"{month}-01", f"{next_month}-01")).fetchone()[0]
    conn.close()
    categories = [dict(r) for r in rows]
    total = round(sum(c["total"] for c in categories), 2)
    return {"month": month, "prev_month": prev_month, "next_month": next_month,
            "total": total, "prev_total": round(prev_total, 2), "income": round(income, 2),
            "saved": round(income - total, 2), "categories": categories}


# ---------- JSON API: everything the React app (frontend/) uses; listed at /docs ----------

def get_expense_or_404(conn, user_id, expense_id):
    rows = query_expenses(conn, user_id, {}, expense_id)
    if not rows:
        raise HTTPException(status_code=404, detail="Expense not found")
    return rows[0]


# a category id from the request must be one of this person's own categories
def own_category_or_404(conn, user_id, category_id):
    if conn.execute("SELECT 1 FROM categories WHERE id = ? AND user_id = ?", (category_id, user_id)).fetchone() is None:
        raise HTTPException(status_code=404, detail="Category not found")


@app.get("/api/expenses", response_model=list[ExpenseOut])
def api_list_expenses(user: CurrentUser, filters: Annotated[dict, Depends(expense_filters)]):
    with closing(get_conn()) as conn:
        return query_expenses(conn, user["id"], filters)


@app.get("/api/expenses/{expense_id}", response_model=ExpenseOut)
def api_get_expense(user: CurrentUser, expense_id: int):
    with closing(get_conn()) as conn:
        return get_expense_or_404(conn, user["id"], expense_id)


@app.post("/api/expenses", response_model=ExpenseOut, status_code=201)
def api_create_expense(user: CurrentUser, expense: ExpenseIn):
    with closing(get_conn()) as conn:
        own_category_or_404(conn, user["id"], expense.category_id)
        cursor = conn.execute("INSERT INTO expenses (title, price, category_id, spent_on, user_id) VALUES (?, ?, ?, ?, ?)",
                              (expense.title, expense.price, expense.category_id, expense.spent_on.isoformat(), user["id"]))
        conn.commit()
        return get_expense_or_404(conn, user["id"], cursor.lastrowid)


@app.put("/api/expenses/{expense_id}", response_model=ExpenseOut)
def api_update_expense(user: CurrentUser, expense_id: int, expense: ExpenseIn):
    with closing(get_conn()) as conn:
        own_category_or_404(conn, user["id"], expense.category_id)
        cursor = conn.execute("""UPDATE expenses SET title = ?, price = ?, category_id = ?, spent_on = ?
                                 WHERE id = ? AND user_id = ?""",
                              (expense.title, expense.price, expense.category_id, expense.spent_on.isoformat(),
                               expense_id, user["id"]))
        conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Expense not found")
        return get_expense_or_404(conn, user["id"], expense_id)


@app.delete("/api/expenses/{expense_id}", status_code=204)
def api_delete_expense(user: CurrentUser, expense_id: int):
    with closing(get_conn()) as conn:
        cursor = conn.execute("DELETE FROM expenses WHERE id = ? AND user_id = ?", (expense_id, user["id"]))
        conn.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Expense not found")
    return Response(status_code=204)


@app.get("/api/reports/monthly", response_model=MonthlyReport)
def api_monthly_report(user: CurrentUser, month: MonthParam = None):
    return monthly_report(month, user["id"])


@app.get("/api/categories", response_model=list[Category])
def api_list_categories(user: CurrentUser):
    with closing(get_conn()) as conn:
        return [dict(r) for r in conn.execute("SELECT id, name FROM categories WHERE user_id = ? ORDER BY name", (user["id"],))]


@app.post("/api/categories", response_model=Category, status_code=201)
def api_create_category(user: CurrentUser, category: CategoryIn):
    with closing(get_conn()) as conn:
        try:
            cursor = conn.execute("INSERT INTO categories (name, user_id) VALUES (?, ?)", (category.name.strip(), user["id"]))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail=f"Category '{category.name.strip()}' already exists")
        conn.commit()
        return {"id": cursor.lastrowid, "name": category.name.strip()}


# the foreign key refuses the delete while expenses still use the category
@app.delete("/api/categories/{category_id}", status_code=204)
def api_delete_category(user: CurrentUser, category_id: int):
    with closing(get_conn()) as conn:
        try:
            cursor = conn.execute("DELETE FROM categories WHERE id = ? AND user_id = ?", (category_id, user["id"]))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="This category still has expenses; delete or move them first")
        conn.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Category not found")
    return Response(status_code=204)


BUDGETS_SQL = """SELECT c.id AS category_id, c.name, b.monthly_limit FROM categories c
                 LEFT JOIN budgets b ON b.category_id = c.id WHERE c.user_id = ?"""


# every category with its limit (null when it has no budget)
@app.get("/api/budgets", response_model=list[Budget])
def api_list_budgets(user: CurrentUser):
    with closing(get_conn()) as conn:
        return [dict(r) for r in conn.execute(BUDGETS_SQL + " ORDER BY c.name", (user["id"],))]


@app.put("/api/budgets/{category_id}", response_model=Budget)
def api_set_budget(user: CurrentUser, category_id: int, budget: BudgetIn):
    with closing(get_conn()) as conn:
        own_category_or_404(conn, user["id"], category_id)
        if budget.monthly_limit is None:
            conn.execute("DELETE FROM budgets WHERE category_id = ?", (category_id,))
        else:
            conn.execute("""INSERT INTO budgets (category_id, monthly_limit) VALUES (?, ?)
                            ON CONFLICT(category_id) DO UPDATE SET monthly_limit = excluded.monthly_limit""",
                         (category_id, budget.monthly_limit))
        conn.commit()
        return dict(conn.execute(BUDGETS_SQL + " AND c.id = ?", (user["id"], category_id)).fetchone())


# ---------- income ----------

def income_filters(from_: Annotated[str, Query(alias="from")] = "", to: str = "", q: str = ""):
    return {"from": from_, "to": to, "q": q}


def query_incomes(conn, user_id, filters, income_id=None):
    # same pattern as query_expenses: always filtered by owner, user values only through ? placeholders
    where, params = ["user_id = ?"], [user_id]
    if income_id is not None:
        where.append("id = ?"); params.append(income_id)
    if filters.get("from"):
        where.append("received_on >= ?"); params.append(filters["from"])
    if filters.get("to"):
        where.append("received_on <= ?"); params.append(filters["to"])
    if filters.get("q"):
        where.append("title LIKE ?"); params.append(f"%{filters['q']}%")
    sql = "SELECT * FROM incomes WHERE " + " AND ".join(where)
    sql += " ORDER BY received_on DESC, id DESC"
    return [dict(r) for r in conn.execute(sql, params)]


def get_income_or_404(conn, user_id, income_id):
    rows = query_incomes(conn, user_id, {}, income_id)
    if not rows:
        raise HTTPException(status_code=404, detail="Income not found")
    return rows[0]


@app.get("/api/incomes", response_model=list[IncomeOut])
def api_list_incomes(user: CurrentUser, filters: Annotated[dict, Depends(income_filters)]):
    with closing(get_conn()) as conn:
        return query_incomes(conn, user["id"], filters)


@app.get("/api/incomes/{income_id}", response_model=IncomeOut)
def api_get_income(user: CurrentUser, income_id: int):
    with closing(get_conn()) as conn:
        return get_income_or_404(conn, user["id"], income_id)


@app.post("/api/incomes", response_model=IncomeOut, status_code=201)
def api_create_income(user: CurrentUser, income: IncomeIn):
    with closing(get_conn()) as conn:
        cursor = conn.execute("INSERT INTO incomes (title, amount, received_on, user_id) VALUES (?, ?, ?, ?)",
                              (income.title, income.amount, income.received_on.isoformat(), user["id"]))
        conn.commit()
        return get_income_or_404(conn, user["id"], cursor.lastrowid)


@app.put("/api/incomes/{income_id}", response_model=IncomeOut)
def api_update_income(user: CurrentUser, income_id: int, income: IncomeIn):
    with closing(get_conn()) as conn:
        cursor = conn.execute("UPDATE incomes SET title = ?, amount = ?, received_on = ? WHERE id = ? AND user_id = ?",
                              (income.title, income.amount, income.received_on.isoformat(), income_id, user["id"]))
        conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Income not found")
        return get_income_or_404(conn, user["id"], income_id)


@app.delete("/api/incomes/{income_id}", status_code=204)
def api_delete_income(user: CurrentUser, income_id: int):
    with closing(get_conn()) as conn:
        cursor = conn.execute("DELETE FROM incomes WHERE id = ? AND user_id = ?", (income_id, user["id"]))
        conn.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Income not found")
    return Response(status_code=204)


# ---------- login ----------

Code = Annotated[str | None, Field(pattern=r"^\d{6}$")]


class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=auth.MAX_PASSWORD)
    code: Code = None  # only needed by people who turned 2FA on


class PasswordChangeIn(BaseModel):
    current_password: str = Field(max_length=auth.MAX_PASSWORD)
    new_password: str = Field(max_length=auth.MAX_PASSWORD)
    code: Code = None


class CodeIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class PasswordAndCodeIn(BaseModel):
    password: str = Field(max_length=auth.MAX_PASSWORD)
    code: Code = None


class NewUserIn(BaseModel):
    username: str = Field(pattern=auth.USERNAME_PATTERN)
    password: str = Field(max_length=auth.MAX_PASSWORD)


class NewPasswordIn(BaseModel):
    password: str = Field(max_length=auth.MAX_PASSWORD)


class UserOut(BaseModel):
    id: int
    username: str
    is_admin: bool
    totp_enabled: bool
    created_at: int


class AuthEvent(BaseModel):
    at: int
    event: str
    ip: str | None
    user_agent: str | None


def client_info(request: Request):
    # the first X-Forwarded-For address is the visitor as seen by the proxy; shown in the activity list only
    ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "")
    return ip, request.headers.get("user-agent", "")


def set_session_cookie(response: Response, token: str):
    # HttpOnly: page scripts can't read it. Secure: HTTPS only. SameSite=Strict: never sent from other sites' pages.
    response.set_cookie(SESSION_COOKIE, token, max_age=auth.SESSION_MAX, path=f"{BASE_PATH}/",
                        secure=True, httponly=True, samesite="strict")


def check_password_and_code(conn, user, username: str, password: str, code: str | None, request: Request, event: str):
    """Shared by sign-in, password change and turning 2FA off: honours the lockout for this username, checks the
    password and (for people with 2FA on) the code, counts failures. The error never says which part was wrong."""
    wait = auth.lock_remaining(conn, username)
    if wait:
        raise HTTPException(status_code=429, detail=f"Too many failed attempts. Try again in {wait} seconds.",
                            headers={"Retry-After": str(wait)})
    password_ok = auth.verify_password(password, user["password_hash"] if user else auth.dummy_hash())
    step = None
    if user and password_ok and user["totp_enabled"]:
        step = auth.verify_totp(user["totp_secret"], code, user["totp_last_step"]) if code else None
        password_ok = step is not None
    if not (user and password_ok):
        auth.record_failure(conn, username)
        auth.log_event(conn, f"{event}_failed", *client_info(request), user_id=user["id"] if user else None)
        conn.commit()
        raise HTTPException(status_code=401, detail="Wrong username, password or code")
    if step is not None:
        conn.execute("UPDATE users SET totp_last_step = ? WHERE id = ?", (step, user["id"]))  # this code is now used up
    auth.record_success(conn, username)


def me_out(user):
    return {"username": user["username"], "is_admin": bool(user["is_admin"]), "totp_enabled": bool(user["totp_enabled"])}


@app.post("/api/auth/login")
def api_login(body: LoginIn, request: Request, response: Response):
    with closing(get_conn()) as conn:
        user = conn.execute("SELECT * FROM users WHERE username = ?", (body.username.strip(),)).fetchone()
        check_password_and_code(conn, user, body.username, body.password, body.code, request, "sign_in")
        token = auth.new_session(conn, user["id"], request.headers.get("user-agent", ""))
        auth.log_event(conn, "sign_in", *client_info(request), user_id=user["id"])
        conn.commit()
    set_session_cookie(response, token)
    return me_out(user)


@app.post("/api/auth/logout", status_code=204)
def api_logout(request: Request):
    with closing(get_conn()) as conn:
        auth.end_session(conn, request.cookies.get(SESSION_COOKIE))
        conn.commit()
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path=f"{BASE_PATH}/", secure=True, httponly=True, samesite="strict")
    return response


@app.get("/api/auth/me")
def api_me(user: CurrentUser):
    return me_out(user)


# sign out every device, including this one
@app.post("/api/auth/logout-all", status_code=204)
def api_logout_all(user: CurrentUser, request: Request):
    with closing(get_conn()) as conn:
        auth.end_other_sessions(conn, user["id"])
        auth.log_event(conn, "signed_out_everywhere", *client_info(request), user_id=user["id"])
        conn.commit()
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path=f"{BASE_PATH}/", secure=True, httponly=True, samesite="strict")
    return response


def load_user(conn, user_id):
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


# needs the current password (and a fresh code if 2FA is on); every other device is signed out afterwards
@app.post("/api/auth/password", status_code=204)
def api_change_password(user: CurrentUser, body: PasswordChangeIn, request: Request):
    problem = auth.password_problem(body.new_password)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    with closing(get_conn()) as conn:
        row = load_user(conn, user["id"])
        check_password_and_code(conn, row, row["username"], body.current_password, body.code, request, "password_change")
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (auth.hash_password(body.new_password), row["id"]))
        auth.end_other_sessions(conn, row["id"], keep_token=request.cookies.get(SESSION_COOKIE))
        auth.log_event(conn, "password_changed", *client_info(request), user_id=row["id"])
        conn.commit()
    return Response(status_code=204)


# ---------- 2FA on/off (optional for everyone except the admin) ----------

# step 1: a new secret, kept as "pending" until the person proves their app has it
@app.post("/api/auth/2fa/setup")
def api_2fa_setup(user: CurrentUser):
    if user["totp_enabled"]:
        raise HTTPException(status_code=409, detail="Two-factor sign-in is already on")
    secret = auth.new_totp_secret()
    with closing(get_conn()) as conn:
        conn.execute("UPDATE users SET totp_pending = ? WHERE id = ?", (secret, user["id"]))
        conn.commit()
    uri = auth.totp_uri(secret, user["username"])
    qr = segno.make(uri, error="m").svg_data_uri(scale=6, border=3, dark="#0b0d0c", light="#ffffff")
    return {"secret": secret, "uri": uri, "qr": qr}


# step 2: the first code from the app switches it on
@app.post("/api/auth/2fa/enable", status_code=204)
def api_2fa_enable(user: CurrentUser, body: CodeIn, request: Request):
    with closing(get_conn()) as conn:
        row = load_user(conn, user["id"])
        step = auth.verify_totp(row["totp_pending"], body.code, 0) if row["totp_pending"] else None
        if step is None:
            raise HTTPException(status_code=400, detail="That code doesn't match. Try the next one from the app.")
        conn.execute("""UPDATE users SET totp_secret = totp_pending, totp_pending = NULL, totp_enabled = 1,
                        totp_last_step = ? WHERE id = ?""", (step, row["id"]))
        auth.log_event(conn, "2fa_enabled", *client_info(request), user_id=row["id"])
        conn.commit()
    return Response(status_code=204)


@app.post("/api/auth/2fa/disable", status_code=204)
def api_2fa_disable(user: CurrentUser, body: PasswordAndCodeIn, request: Request):
    if user["is_admin"]:
        raise HTTPException(status_code=403, detail="The admin account must keep two-factor sign-in on")
    with closing(get_conn()) as conn:
        row = load_user(conn, user["id"])
        check_password_and_code(conn, row, row["username"], body.password, body.code, request, "2fa_disable")
        conn.execute("UPDATE users SET totp_enabled = 0, totp_secret = '', totp_last_step = 0 WHERE id = ?", (row["id"],))
        auth.log_event(conn, "2fa_disabled", *client_info(request), user_id=row["id"])
        conn.commit()
    return Response(status_code=204)


@app.get("/api/auth/activity", response_model=list[AuthEvent])
def api_auth_activity(user: CurrentUser):
    with closing(get_conn()) as conn:
        return [dict(r) for r in conn.execute("""SELECT at, event, ip, user_agent FROM auth_events WHERE user_id = ?
                                                 ORDER BY id DESC LIMIT 20""", (user["id"],))]


# ---------- people (admin only): accounts are created by the admin, never by public sign-up ----------

def other_user_or_404(conn, admin, user_id):
    row = load_user(conn, user_id)
    if row is None or row["id"] == admin["id"] or row["is_admin"]:
        raise HTTPException(status_code=404, detail="User not found")  # the admin account is managed with manage.py
    return row


@app.get("/api/users", response_model=list[UserOut])
def api_list_users(admin: AdminUser):
    with closing(get_conn()) as conn:
        return [dict(r) for r in conn.execute("SELECT id, username, is_admin, totp_enabled, created_at FROM users ORDER BY id")]


@app.post("/api/users", response_model=UserOut, status_code=201)
def api_create_user(admin: AdminUser, body: NewUserIn, request: Request):
    with closing(get_conn()) as conn:
        try:
            auth.create_user(conn, body.username, body.password)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail=f"The username '{body.username}' is taken")
        auth.log_event(conn, f"created_user:{body.username}", *client_info(request), user_id=admin["id"])
        conn.commit()
        return dict(conn.execute("SELECT id, username, is_admin, totp_enabled, created_at FROM users WHERE username = ?",
                                 (body.username,)).fetchone())


# for someone who forgot theirs: new password, all their devices signed out, lockout cleared
@app.post("/api/users/{user_id}/password", status_code=204)
def api_reset_user_password(admin: AdminUser, user_id: int, body: NewPasswordIn, request: Request):
    problem = auth.password_problem(body.password)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    with closing(get_conn()) as conn:
        row = other_user_or_404(conn, admin, user_id)
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (auth.hash_password(body.password), row["id"]))
        auth.end_other_sessions(conn, row["id"])
        auth.record_success(conn, row["username"])
        auth.log_event(conn, "password_reset_by_admin", *client_info(request), user_id=row["id"])
        conn.commit()
    return Response(status_code=204)


# for someone who lost their phone: 2FA off, all their devices signed out
@app.post("/api/users/{user_id}/reset-2fa", status_code=204)
def api_reset_user_2fa(admin: AdminUser, user_id: int, request: Request):
    with closing(get_conn()) as conn:
        row = other_user_or_404(conn, admin, user_id)
        conn.execute("UPDATE users SET totp_enabled = 0, totp_secret = '', totp_pending = NULL, totp_last_step = 0 WHERE id = ?",
                     (row["id"],))
        auth.end_other_sessions(conn, row["id"])
        auth.log_event(conn, "2fa_reset_by_admin", *client_info(request), user_id=row["id"])
        conn.commit()
    return Response(status_code=204)


# deletes the account and everything it owns (categories, budgets, expenses, income, sessions)
@app.delete("/api/users/{user_id}", status_code=204)
def api_delete_user(admin: AdminUser, user_id: int, request: Request):
    with closing(get_conn()) as conn:
        row = other_user_or_404(conn, admin, user_id)
        conn.execute("DELETE FROM users WHERE id = ?", (row["id"],))
        auth.log_event(conn, f"deleted_user:{row['username']}", *client_info(request), user_id=admin["id"])
        conn.commit()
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
