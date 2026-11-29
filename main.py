# tools that python can use, and they dont exist by default in python
from fastapi import FastAPI
from fastapi import Request
from fastapi import Query, Depends, Response
from fastapi.responses import JSONResponse
from fastapi import HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.gzip import GZipMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException
from pathlib import Path
from pydantic import BaseModel, Field
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
import sqlite3
from contextlib import closing
from urllib.parse import urlsplit
import os
import time
import segno
import auth
import rates

# which database file to use. Tests and the deployed app set DB_PATH to their own file;
# when it is not set, we use tracker.db like before.
DB_PATH = os.environ.get("DB_PATH", "tracker.db")


# connect the database to the python app.
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    # SQLite ignores foreign keys unless every connection turns them on
    conn.execute("PRAGMA foreign_keys = ON")
    # with WAL (switched on in run_migrations), NORMAL is crash-safe and avoids a disk flush on every save
    conn.execute("PRAGMA synchronous = NORMAL")
    return conn 


# ---------- login settings ----------
# BASE_PATH: where the app lives behind the proxy ("/expenses" in production, "" locally); the session cookie
# is limited to that path. DOCS=0 hides /docs and /openapi.json in production, so strangers can't map the API.
BASE_PATH = os.environ.get("BASE_PATH", "").rstrip("/")
DOCS = os.environ.get("DOCS", "1") != "0"
# At the root of its own host the cookie gets the __Host- prefix: browsers then insist on Secure, Path=/ and no
# Domain, so it can never be set or read by another host or path. Under a path prefix only __Secure- is possible.
SESSION_COOKIE = "__Host-session" if not BASE_PATH else "__Secure-session"
MAX_BODY = 1024 * 1024  # 1 MB: no request to this app is anywhere near that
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
    # refuse oversized bodies up front (the reverse proxy used to do this; now the app does it itself)
    if int(request.headers.get("content-length") or 0) > MAX_BODY:
        return JSONResponse({"detail": "Request too large"}, status_code=413)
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
    # 35-44: two currencies. Every expense and income is in USD or IQD and keeps the IQD-per-USD rate of the day it
    # was saved, so old months never change when the rate moves. Each person picks a main currency for totals and
    # can set their own rate. Older rows were all dollars; their rate is unknown, 1,500 is close to the late-2026 rate.
    "ALTER TABLE users ADD COLUMN main_currency TEXT NOT NULL DEFAULT 'USD' CHECK (main_currency IN ('USD', 'IQD'))",
    "ALTER TABLE users ADD COLUMN rate_override REAL",
    "ALTER TABLE expenses ADD COLUMN currency TEXT NOT NULL DEFAULT 'USD' CHECK (currency IN ('USD', 'IQD'))",
    "ALTER TABLE expenses ADD COLUMN iqd_per_usd REAL NOT NULL DEFAULT 1500",
    "ALTER TABLE incomes ADD COLUMN currency TEXT NOT NULL DEFAULT 'USD' CHECK (currency IN ('USD', 'IQD'))",
    "ALTER TABLE incomes ADD COLUMN iqd_per_usd REAL NOT NULL DEFAULT 1500",
    # savings categories: money put aside, counted apart from spending; a goal tracks one of them
    "ALTER TABLE categories ADD COLUMN kind TEXT NOT NULL DEFAULT 'spending' CHECK (kind IN ('spending', 'savings'))",
    "ALTER TABLE budgets ADD COLUMN currency TEXT NOT NULL DEFAULT 'USD' CHECK (currency IN ('USD', 'IQD'))",
    """
    CREATE TABLE goals(
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category_id INTEGER NOT NULL UNIQUE REFERENCES categories(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    target REAL NOT NULL,
    currency TEXT NOT NULL CHECK (currency IN ('USD', 'IQD')),
    created_at INTEGER NOT NULL)
    """,
    "CREATE TABLE exchange_rate(id INTEGER PRIMARY KEY CHECK (id = 1), iqd_per_usd REAL NOT NULL, source TEXT NOT NULL, as_of TEXT NOT NULL, fetched_at INTEGER NOT NULL)",
    # 45-56: money as whole minor units (cents for USD, dinars for IQD) instead of floating point, so sums are exact.
    # Each money column gets an INTEGER twin filled from the old value, then the old REAL column is dropped.
    "ALTER TABLE expenses ADD COLUMN price_minor INTEGER NOT NULL DEFAULT 0",
    "UPDATE expenses SET price_minor = CAST(ROUND(price * CASE currency WHEN 'USD' THEN 100 ELSE 1 END) AS INTEGER)",
    "ALTER TABLE expenses DROP COLUMN price",
    "ALTER TABLE incomes ADD COLUMN amount_minor INTEGER NOT NULL DEFAULT 0",
    "UPDATE incomes SET amount_minor = CAST(ROUND(amount * CASE currency WHEN 'USD' THEN 100 ELSE 1 END) AS INTEGER)",
    "ALTER TABLE incomes DROP COLUMN amount",
    "ALTER TABLE budgets ADD COLUMN limit_minor INTEGER NOT NULL DEFAULT 0",
    "UPDATE budgets SET limit_minor = CAST(ROUND(monthly_limit * CASE currency WHEN 'USD' THEN 100 ELSE 1 END) AS INTEGER)",
    "ALTER TABLE budgets DROP COLUMN monthly_limit",
    "ALTER TABLE goals ADD COLUMN target_minor INTEGER NOT NULL DEFAULT 0",
    "UPDATE goals SET target_minor = CAST(ROUND(target * CASE currency WHEN 'USD' THEN 100 ELSE 1 END) AS INTEGER)",
    "ALTER TABLE goals DROP COLUMN target",
    # 57-58: indexes for lookups that scanned whole tables: expenses by category (goal progress, "category still in
    # use?" checks) and the sign-in activity list per person
    "CREATE INDEX idx_expenses_category ON expenses(category_id)",
    "CREATE INDEX idx_auth_events_user ON auth_events(user_id, id)",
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
    # WAL mode: readers keep reading while someone saves (the default mode blocks them). It is stored in the
    # database file, so this only does work the first time.
    conn.execute("PRAGMA journal_mode = WAL")
    #close the connection between database and python app
    conn.close()


run_migrations()


# The rules for one expense, written once and used by the create and update API routes.
# FastAPI checks every submitted body against these rules before our function runs;
# if any rule fails, it answers 422 with the reason and our code never sees the bad data.
Currency = Literal["USD", "IQD"]


class ExpenseIn(BaseModel):
    title: str = Field(max_length=100, pattern=r"\S")    # \S = must contain at least one non-space character
    price: Decimal = Field(gt=0, lt=10**12, allow_inf_nan=False)  # greater than 0; rejects "inf" and "nan"
    category_id: int
    spent_on: date                                        # must be a real YYYY-MM-DD date (2026-02-30 fails)
    currency: Currency | None = None                      # left out: the person's main currency


# What the JSON API sends back (F6). Separate from ExpenseIn so old rows never fail the input rules on the way out.
class ExpenseOut(BaseModel):
    id: int
    title: str
    price: float
    category_id: int
    category: str
    spent_on: date
    currency: Currency
    iqd_per_usd: float  # the rate on the day it was saved


class CategoryTotal(BaseModel):
    category_id: int
    name: str
    kind: str
    n: int
    total: float                  # in the report's currency
    monthly_limit: float | None   # converted to the report's currency


# every amount is in the person's main currency (currency), converted with each entry's own rate
class MonthlyReport(BaseModel):
    month: str
    prev_month: str
    next_month: str
    currency: Currency
    iqd_per_usd: float     # the rate used for budgets (the person's current rate)
    total: float           # spent this month (spending categories)
    prev_total: float      # spent the month before, for "vs last month"
    income: float
    put_aside: float       # moved into savings categories
    left: float            # income - spent - put aside; negative means more went out than came in
    categories: list[CategoryTotal]


class IncomeIn(BaseModel):
    title: str = Field(max_length=100, pattern=r"\S")
    amount: Decimal = Field(gt=0, lt=10**12, allow_inf_nan=False)
    received_on: date
    currency: Currency | None = None


class IncomeOut(BaseModel):
    id: int
    title: str
    amount: float
    received_on: date
    currency: Currency
    iqd_per_usd: float


CategoryKind = Literal["spending", "savings"]


class CategoryIn(BaseModel):
    name: str = Field(max_length=50, pattern=r"\S")
    kind: CategoryKind = "spending"


class Category(BaseModel):
    id: int
    name: str
    kind: CategoryKind


# monthly_limit null = remove the budget
class BudgetIn(BaseModel):
    monthly_limit: Decimal | None = Field(default=None, gt=0, lt=10**12, allow_inf_nan=False)
    currency: Currency | None = None


class Budget(BaseModel):
    category_id: int
    name: str
    monthly_limit: float | None
    currency: Currency | None


class GoalIn(BaseModel):
    name: str = Field(max_length=60, pattern=r"\S")
    target: Decimal = Field(gt=0, lt=10**12, allow_inf_nan=False)
    currency: Currency
    category_id: int  # the savings category whose money counts toward the goal


class GoalOut(BaseModel):
    id: int
    name: str
    target: float
    currency: Currency
    category_id: int
    category: str
    saved: float  # everything in the savings category, converted to the goal's currency
    created_at: int


class CurrencySettingsIn(BaseModel):
    main_currency: Currency
    rate_override: float | None = Field(default=None, gt=rates.SANE[0], lt=rates.SANE[1])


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


def expense_where(user_id, filters, expense_id=None):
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
    return " AND ".join(where), params


def query_expenses(conn, user_id, filters, expense_id=None, limit=None):
    where, params = expense_where(user_id, filters, expense_id)
    sql = f"""SELECT e.id, e.title, e.category_id, e.spent_on, e.currency, e.iqd_per_usd,
                     {MAJOR.format(a="e.price_minor", cur="e.currency")} AS price, c.name AS category
              FROM expenses e JOIN categories c ON c.id = e.category_id
              WHERE {where} ORDER BY e.spent_on DESC, e.id DESC"""
    if limit is not None:
        sql += " LIMIT ?"; params.append(limit)
    return [dict(r) for r in conn.execute(sql, params)]


MonthParam = Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


def shift_month(month, n):
    """shift_month("2026-01", -1) == "2025-12"."""
    y, m = divmod(int(month[:4]) * 12 + int(month[5:]) - 1 + n, 12)
    return f"{y}-{m + 1:02d}"


# Sums in cents (usd) and in dinars (iqd): same-currency rows add up exactly as integers, rows in the other currency
# are converted with the rate stored on that row. {a} is a minor-units column. Fixed SQL, no user input.
AS_USD = "SUM(CASE WHEN {t}.currency = 'USD' THEN {a} ELSE {a} * 100.0 / {t}.iqd_per_usd END)"
AS_IQD = "SUM(CASE WHEN {t}.currency = 'IQD' THEN {a} ELSE {a} / 100.0 * {t}.iqd_per_usd END)"
# a minor-units column shown as a normal amount (12.5 dollars, 25000 dinars)
MAJOR = "({a} * 1.0 / CASE {cur} WHEN 'USD' THEN 100 ELSE 1 END)"


def minor_or_422(amount, currency):
    try:
        return rates.to_minor(amount, currency)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


def sums(t, a):
    return f"{AS_USD.format(t=t, a=a)} AS usd, {AS_IQD.format(t=t, a=a)} AS iqd"


def pick(row, currency):
    """The usd (cents) or iqd column as a normal amount in that currency, rounded (0 when there were no rows)."""
    minor = (row["usd"] if currency == "USD" else row["iqd"]) or 0
    return rates.round_money(rates.to_major(minor, currency), currency)


def monthly_report(month, user):
    if month is None:
        month = date.today().strftime("%Y-%m")
    next_month, prev_month = shift_month(month, 1), shift_month(month, -1)
    main, uid = user["main_currency"], user["id"]
    conn = get_conn()
    rate_now = rates.effective_rate(conn, user)
    # every category with spending this month or a budget; a date range (not LIKE '2026-11%') so the index is used
    rows = conn.execute(f"""
        SELECT c.id AS category_id, c.name, c.kind, COALESCE(s.n, 0) AS n, s.usd, s.iqd,
               b.limit_minor, b.currency AS budget_currency
        FROM categories c
        LEFT JOIN (SELECT e.category_id, COUNT(*) AS n, {sums("e", "e.price_minor")} FROM expenses e
                   WHERE e.user_id = ? AND e.spent_on >= ? AND e.spent_on < ? GROUP BY e.category_id) s
               ON s.category_id = c.id
        LEFT JOIN budgets b ON b.category_id = c.id
        WHERE c.user_id = ? AND (s.n IS NOT NULL OR b.limit_minor IS NOT NULL)""",
        (uid, f"{month}-01", f"{next_month}-01", uid)).fetchall()
    prev = conn.execute(f"""SELECT {sums("e", "e.price_minor")} FROM expenses e JOIN categories c ON c.id = e.category_id
                            WHERE e.user_id = ? AND c.kind = 'spending' AND e.spent_on >= ? AND e.spent_on < ?""",
                        (uid, f"{prev_month}-01", f"{month}-01")).fetchone()
    income = conn.execute(f"""SELECT {sums("i", "i.amount_minor")} FROM incomes i
                              WHERE i.user_id = ? AND i.received_on >= ? AND i.received_on < ?""",
                          (uid, f"{month}-01", f"{next_month}-01")).fetchone()
    conn.close()
    categories = sorted(({
        "category_id": r["category_id"], "name": r["name"], "kind": r["kind"], "n": r["n"],
        "total": pick(r, main),
        "monthly_limit": None if r["limit_minor"] is None else rates.round_money(rates.convert(
            rates.to_major(r["limit_minor"], r["budget_currency"]), r["budget_currency"], main, rate_now), main),
    } for r in rows), key=lambda c: (-c["total"], c["name"].lower()))
    spent = sum(c["total"] for c in categories if c["kind"] == "spending")
    put_aside = sum(c["total"] for c in categories if c["kind"] == "savings")
    income_total = pick(income, main)
    r = lambda x: rates.round_money(x, main)
    return {"month": month, "prev_month": prev_month, "next_month": next_month, "currency": main, "iqd_per_usd": rate_now,
            "total": r(spent), "prev_total": r(pick(prev, main)), "income": r(income_total), "put_aside": r(put_aside),
            "left": r(income_total - spent - put_aside), "categories": categories}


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


# newest first; limit = how many to show (the page asks for 50, then "Load more" asks for 100, ...)
Limit = Annotated[int | None, Query(ge=1, le=1000)]


class Summary(BaseModel):
    count: int
    total: float       # in the person's main currency, each row converted with its own rate
    currency: Currency


@app.get("/api/expenses", response_model=list[ExpenseOut])
def api_list_expenses(user: CurrentUser, filters: Annotated[dict, Depends(expense_filters)], limit: Limit = None):
    with closing(get_conn()) as conn:
        return query_expenses(conn, user["id"], filters, limit=limit)


# count and total of everything matching the filters (not just the rows on screen)
@app.get("/api/expenses/summary", response_model=Summary)
def api_expenses_summary(user: CurrentUser, filters: Annotated[dict, Depends(expense_filters)]):
    where, params = expense_where(user["id"], filters)
    with closing(get_conn()) as conn:
        row = conn.execute(f"SELECT COUNT(*) AS n, {sums('e', 'e.price_minor')} FROM expenses e WHERE {where}", params).fetchone()
    return {"count": row["n"], "total": pick(row, user["main_currency"]), "currency": user["main_currency"]}


@app.get("/api/expenses/{expense_id}", response_model=ExpenseOut)
def api_get_expense(user: CurrentUser, expense_id: int):
    with closing(get_conn()) as conn:
        return get_expense_or_404(conn, user["id"], expense_id)


@app.post("/api/expenses", response_model=ExpenseOut, status_code=201)
def api_create_expense(user: CurrentUser, expense: ExpenseIn):
    with closing(get_conn()) as conn:
        own_category_or_404(conn, user["id"], expense.category_id)
        currency = expense.currency or user["main_currency"]
        cursor = conn.execute("""INSERT INTO expenses (title, price_minor, category_id, spent_on, user_id, currency, iqd_per_usd)
                                 VALUES (?, ?, ?, ?, ?, ?, ?)""",
                              (expense.title, minor_or_422(expense.price, currency), expense.category_id,
                               expense.spent_on.isoformat(), user["id"], currency, rates.effective_rate(conn, user)))
        conn.commit()
        return get_expense_or_404(conn, user["id"], cursor.lastrowid)


@app.put("/api/expenses/{expense_id}", response_model=ExpenseOut)
def api_update_expense(user: CurrentUser, expense_id: int, expense: ExpenseIn):
    with closing(get_conn()) as conn:
        own_category_or_404(conn, user["id"], expense.category_id)
        existing = conn.execute("SELECT currency FROM expenses WHERE id = ? AND user_id = ?", (expense_id, user["id"])).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Expense not found")
        currency = expense.currency or existing["currency"]
        # the stored rate stays the one from the day the entry was first saved
        cursor = conn.execute("""UPDATE expenses SET title = ?, price_minor = ?, category_id = ?, spent_on = ?,
                                 currency = ? WHERE id = ? AND user_id = ?""",
                              (expense.title, minor_or_422(expense.price, currency), expense.category_id,
                               expense.spent_on.isoformat(), currency, expense_id, user["id"]))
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


class TrendPoint(BaseModel):
    month: str
    income: float
    spent: float  # spending categories only, like the monthly report


class Trend(BaseModel):
    currency: Currency
    points: list[TrendPoint]


# income and spending for several months in two grouped queries (the chart used to make one report call per month)
@app.get("/api/reports/trend", response_model=Trend)
def api_trend(user: CurrentUser, month: MonthParam = None, months: Annotated[int, Query(ge=1, le=24)] = 6):
    month = month or date.today().strftime("%Y-%m")
    keys = [shift_month(month, n) for n in range(-(months - 1), 1)]
    span = (user["id"], f"{keys[0]}-01", f"{shift_month(month, 1)}-01")
    with closing(get_conn()) as conn:
        spent = {r["m"]: r for r in conn.execute(f"""
            SELECT substr(e.spent_on, 1, 7) AS m, {sums("e", "e.price_minor")}
            FROM expenses e JOIN categories c ON c.id = e.category_id
            WHERE e.user_id = ? AND c.kind = 'spending' AND e.spent_on >= ? AND e.spent_on < ? GROUP BY m""", span)}
        income = {r["m"]: r for r in conn.execute(f"""
            SELECT substr(i.received_on, 1, 7) AS m, {sums("i", "i.amount_minor")}
            FROM incomes i WHERE i.user_id = ? AND i.received_on >= ? AND i.received_on < ? GROUP BY m""", span)}
    cur = user["main_currency"]
    zero = {"usd": 0, "iqd": 0}
    return {"currency": cur, "points": [{"month": m, "income": pick(income.get(m, zero), cur),
                                         "spent": pick(spent.get(m, zero), cur)} for m in keys]}


@app.get("/api/reports/monthly", response_model=MonthlyReport)
def api_monthly_report(user: CurrentUser, month: MonthParam = None):
    return monthly_report(month, user)


@app.get("/api/categories", response_model=list[Category])
def api_list_categories(user: CurrentUser):
    with closing(get_conn()) as conn:
        return [dict(r) for r in conn.execute("SELECT id, name, kind FROM categories WHERE user_id = ? ORDER BY name",
                                              (user["id"],))]


@app.post("/api/categories", response_model=Category, status_code=201)
def api_create_category(user: CurrentUser, category: CategoryIn):
    with closing(get_conn()) as conn:
        try:
            cursor = conn.execute("INSERT INTO categories (name, user_id, kind) VALUES (?, ?, ?)",
                                  (category.name.strip(), user["id"], category.kind))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail=f"Category '{category.name.strip()}' already exists")
        conn.commit()
        return {"id": cursor.lastrowid, "name": category.name.strip(), "kind": category.kind}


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


BUDGETS_SQL = f"""SELECT c.id AS category_id, c.name, {MAJOR.format(a="b.limit_minor", cur="b.currency")} AS monthly_limit,
                         b.currency FROM categories c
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
            currency = budget.currency or user["main_currency"]
            conn.execute("""INSERT INTO budgets (category_id, limit_minor, currency) VALUES (?, ?, ?)
                            ON CONFLICT(category_id) DO UPDATE SET limit_minor = excluded.limit_minor,
                            currency = excluded.currency""",
                         (category_id, minor_or_422(budget.monthly_limit, currency), currency))
        conn.commit()
        return dict(conn.execute(BUDGETS_SQL + " AND c.id = ?", (user["id"], category_id)).fetchone())


# ---------- income ----------

def income_filters(from_: Annotated[str, Query(alias="from")] = "", to: str = "", q: str = ""):
    return {"from": from_, "to": to, "q": q}


def income_where(user_id, filters, income_id=None):
    # same pattern as expense_where: always filtered by owner, user values only through ? placeholders
    where, params = ["user_id = ?"], [user_id]
    if income_id is not None:
        where.append("id = ?"); params.append(income_id)
    if filters.get("from"):
        where.append("received_on >= ?"); params.append(filters["from"])
    if filters.get("to"):
        where.append("received_on <= ?"); params.append(filters["to"])
    if filters.get("q"):
        where.append("title LIKE ?"); params.append(f"%{filters['q']}%")
    return " AND ".join(where), params


def query_incomes(conn, user_id, filters, income_id=None, limit=None):
    where, params = income_where(user_id, filters, income_id)
    sql = f"""SELECT id, title, received_on, currency, iqd_per_usd,
                     {MAJOR.format(a="amount_minor", cur="currency")} AS amount
              FROM incomes WHERE {where} ORDER BY received_on DESC, id DESC"""
    if limit is not None:
        sql += " LIMIT ?"; params.append(limit)
    return [dict(r) for r in conn.execute(sql, params)]


def get_income_or_404(conn, user_id, income_id):
    rows = query_incomes(conn, user_id, {}, income_id)
    if not rows:
        raise HTTPException(status_code=404, detail="Income not found")
    return rows[0]


@app.get("/api/incomes", response_model=list[IncomeOut])
def api_list_incomes(user: CurrentUser, filters: Annotated[dict, Depends(income_filters)], limit: Limit = None):
    with closing(get_conn()) as conn:
        return query_incomes(conn, user["id"], filters, limit=limit)


@app.get("/api/incomes/summary", response_model=Summary)
def api_incomes_summary(user: CurrentUser, filters: Annotated[dict, Depends(income_filters)]):
    where, params = income_where(user["id"], filters)
    with closing(get_conn()) as conn:
        row = conn.execute(f"SELECT COUNT(*) AS n, {sums('i', 'i.amount_minor')} FROM incomes i WHERE {where}",
                           params).fetchone()
    return {"count": row["n"], "total": pick(row, user["main_currency"]), "currency": user["main_currency"]}


@app.get("/api/incomes/{income_id}", response_model=IncomeOut)
def api_get_income(user: CurrentUser, income_id: int):
    with closing(get_conn()) as conn:
        return get_income_or_404(conn, user["id"], income_id)


@app.post("/api/incomes", response_model=IncomeOut, status_code=201)
def api_create_income(user: CurrentUser, income: IncomeIn):
    with closing(get_conn()) as conn:
        currency = income.currency or user["main_currency"]
        cursor = conn.execute("""INSERT INTO incomes (title, amount_minor, received_on, user_id, currency, iqd_per_usd)
                                 VALUES (?, ?, ?, ?, ?, ?)""",
                              (income.title, minor_or_422(income.amount, currency), income.received_on.isoformat(),
                               user["id"], currency, rates.effective_rate(conn, user)))
        conn.commit()
        return get_income_or_404(conn, user["id"], cursor.lastrowid)


@app.put("/api/incomes/{income_id}", response_model=IncomeOut)
def api_update_income(user: CurrentUser, income_id: int, income: IncomeIn):
    with closing(get_conn()) as conn:
        existing = conn.execute("SELECT currency FROM incomes WHERE id = ? AND user_id = ?", (income_id, user["id"])).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Income not found")
        currency = income.currency or existing["currency"]
        cursor = conn.execute("""UPDATE incomes SET title = ?, amount_minor = ?, received_on = ?, currency = ?
                                 WHERE id = ? AND user_id = ?""",
                              (income.title, minor_or_422(income.amount, currency), income.received_on.isoformat(),
                               currency, income_id, user["id"]))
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


# ---------- savings goals ----------

GOALS_SQL = f"""SELECT g.id, g.name, {MAJOR.format(a="g.target_minor", cur="g.currency")} AS target, g.currency,
                       g.category_id, g.created_at, c.name AS category,
                       (SELECT {AS_USD.format(t="e", a="e.price_minor")} FROM expenses e WHERE e.category_id = g.category_id) AS usd,
                       (SELECT {AS_IQD.format(t="e", a="e.price_minor")} FROM expenses e WHERE e.category_id = g.category_id) AS iqd
                FROM goals g JOIN categories c ON c.id = g.category_id WHERE g.user_id = ?"""


def goal_out(row):
    return {**{k: row[k] for k in ("id", "name", "target", "currency", "category_id", "category", "created_at")},
            "saved": pick(row, row["currency"])}


def own_savings_category_or_422(conn, user_id, category_id):
    row = conn.execute("SELECT kind FROM categories WHERE id = ? AND user_id = ?", (category_id, user_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Category not found")
    if row["kind"] != "savings":
        raise HTTPException(status_code=422, detail="A goal needs a savings category")


@app.get("/api/goals", response_model=list[GoalOut])
def api_list_goals(user: CurrentUser):
    with closing(get_conn()) as conn:
        return [goal_out(r) for r in conn.execute(GOALS_SQL + " ORDER BY g.created_at", (user["id"],))]


def save_goal(conn, user, goal: GoalIn, goal_id=None):
    own_savings_category_or_422(conn, user["id"], goal.category_id)
    target = minor_or_422(goal.target, goal.currency)
    try:
        if goal_id is None:
            goal_id = conn.execute("""INSERT INTO goals (user_id, category_id, name, target_minor, currency, created_at)
                                      VALUES (?, ?, ?, ?, ?, ?)""",
                                   (user["id"], goal.category_id, goal.name.strip(), target, goal.currency,
                                    int(time.time()))).lastrowid
        elif conn.execute("""UPDATE goals SET category_id = ?, name = ?, target_minor = ?, currency = ?
                             WHERE id = ? AND user_id = ?""",
                          (goal.category_id, goal.name.strip(), target, goal.currency, goal_id, user["id"])).rowcount == 0:
            raise HTTPException(status_code=404, detail="Goal not found")
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="That savings category already has a goal")
    conn.commit()
    return goal_out(conn.execute(GOALS_SQL + " AND g.id = ?", (user["id"], goal_id)).fetchone())


@app.post("/api/goals", response_model=GoalOut, status_code=201)
def api_create_goal(user: CurrentUser, goal: GoalIn):
    with closing(get_conn()) as conn:
        return save_goal(conn, user, goal)


@app.put("/api/goals/{goal_id}", response_model=GoalOut)
def api_update_goal(user: CurrentUser, goal_id: int, goal: GoalIn):
    with closing(get_conn()) as conn:
        return save_goal(conn, user, goal, goal_id)


# deleting a goal keeps the savings category and the money in it
@app.delete("/api/goals/{goal_id}", status_code=204)
def api_delete_goal(user: CurrentUser, goal_id: int):
    with closing(get_conn()) as conn:
        cursor = conn.execute("DELETE FROM goals WHERE id = ? AND user_id = ?", (goal_id, user["id"]))
        conn.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Goal not found")
    return Response(status_code=204)


# ---------- currency: main currency, live rate, optional own rate ----------

def currency_out(conn, user, override=None, main=None):
    live = rates.live_rate(conn)
    override = user["rate_override"] if override is None and main is None else override
    return {"main_currency": main or user["main_currency"], "rate_override": override, "live": live,
            "iqd_per_usd": override or live["rate"]}


@app.get("/api/currency")
def api_get_currency(user: CurrentUser):
    with closing(get_conn()) as conn:
        return currency_out(conn, user)


@app.put("/api/currency")
def api_set_currency(user: CurrentUser, body: CurrencySettingsIn):
    with closing(get_conn()) as conn:
        conn.execute("UPDATE users SET main_currency = ?, rate_override = ? WHERE id = ?",
                     (body.main_currency, body.rate_override, user["id"]))
        conn.commit()
        return currency_out(conn, user, override=body.rate_override, main=body.main_currency)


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
    return {"username": user["username"], "is_admin": bool(user["is_admin"]), "totp_enabled": bool(user["totp_enabled"]),
            "main_currency": user["main_currency"]}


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
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or path.startswith("api"):
                raise
            response = await super().get_response("index.html", scope)
            path = "index.html"
        # Vite puts a content hash in every file name under assets/, so those can be cached for a year;
        # the page itself must always be re-checked so a new build is picked up straight away.
        response.headers["Cache-Control"] = ("public, max-age=31536000, immutable" if path.startswith("assets/")
                                             else "no-cache")
        return response


class CompressPagesOnly:
    """gzip for the page and its files, never for /api: API answers can hold secrets (e.g. the 2FA set-up key),
    and compressing secrets next to attacker-chosen text can leak them through the size (the BREACH attack)."""
    def __init__(self, app):
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=1000)

    async def __call__(self, scope, receive, send):
        api = scope["type"] == "http" and scope["path"].startswith("/api/")
        await (self.app if api else self.gzip)(scope, receive, send)


app.add_middleware(CompressPagesOnly)


FRONTEND_DIST = Path(__file__).parent / "frontend" / "dist"
if FRONTEND_DIST.is_dir():  # tests run without a build; mounted last so /api and /docs win
    app.mount("/", SPAStaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
