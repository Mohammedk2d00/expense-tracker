"""Database: where the file is, how to connect, and the list of migrations that build its tables."""

import os
import sqlite3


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
    # 59: "sudo mode": until this time the session may do admin actions without a new authenticator code
    "ALTER TABLE sessions ADD COLUMN confirmed_until INTEGER NOT NULL DEFAULT 0",
    # 60-61: repeating entries (rent, salary). next_month = the first month not yet added or skipped; the entry for it
    # is due on that month's "day" (31 = the last day of shorter months). A category in use can't be deleted.
    """
    CREATE TABLE recurring(
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('expense', 'income')),
    title TEXT NOT NULL,
    amount_minor INTEGER NOT NULL,
    currency TEXT NOT NULL CHECK (currency IN ('USD', 'IQD')),
    category_id INTEGER REFERENCES categories(id),
    day INTEGER NOT NULL CHECK (day BETWEEN 1 AND 31),
    next_month TEXT NOT NULL,
    created_at INTEGER NOT NULL)
    """,
    "CREATE INDEX idx_recurring_user ON recurring(user_id, next_month)",
    # 62-63: monthly plan. The income a person expects each month, typed in; NULL = use their repeating income items.
    "ALTER TABLE users ADD COLUMN expected_income_minor INTEGER",
    "ALTER TABLE users ADD COLUMN expected_income_currency TEXT CHECK (expected_income_currency IN ('USD', 'IQD'))",
    # 64: the key the Claude app's connector uses to read one person's data (read-only, /mcp). Only its hash is kept.
    """
    CREATE TABLE connector_keys(
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    key_hash TEXT NOT NULL UNIQUE,
    created_at INTEGER NOT NULL,
    last_used INTEGER)
    """,
    # 65: "paid from savings": a purchase paid with money put aside earlier in a savings category. It counts as
    # spending in its own category and takes that much back out of the savings category, so Left drops only once.
    "ALTER TABLE expenses ADD COLUMN paid_from INTEGER REFERENCES categories(id)",
    # 66-67: budget rollover. rollover_since = the first month whose unspent amount carries on (NULL = off);
    # carried_minor = what had already carried into that month (kept when the limit changes), in the budget's currency.
    "ALTER TABLE budgets ADD COLUMN rollover_since TEXT",
    "ALTER TABLE budgets ADD COLUMN carried_minor INTEGER NOT NULL DEFAULT 0",
    # 68-70: the month starts on payday. An income marked as salary starts a new cycle (app/cycles.py); a repeating
    # income marked as salary passes the mark on to the entries it adds.
    "ALTER TABLE incomes ADD COLUMN is_salary INTEGER NOT NULL DEFAULT 0 CHECK (is_salary IN (0, 1))",
    "ALTER TABLE recurring ADD COLUMN is_salary INTEGER NOT NULL DEFAULT 0 CHECK (is_salary IN (0, 1))",
    "CREATE INDEX idx_incomes_salary ON incomes(user_id, is_salary, received_on)",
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
