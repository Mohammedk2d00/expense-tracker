"""Starts the app for the browser tests: a fresh throwaway database with test accounts, a fixed exchange rate
(the tests never call the internet), served on 127.0.0.1:$E2E_PORT. Started by playwright.config.ts."""
import os
import random
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
os.environ["DB_PATH"] = str(Path(tempfile.mkdtemp(prefix="e2e-")) / "tracker.db")
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import uvicorn  # noqa: E402

import auth  # noqa: E402
import rates  # noqa: E402

rates.fetch_live = lambda: (1500.0, "test rate", "2026-11-29")

from app import db  # noqa: E402

db.run_migrations()
conn = db.get_conn()
auth.create_user(conn, "owner", "owner passphrase 123", is_admin=True)
conn.execute("UPDATE users SET totp_secret = ? WHERE username = 'owner'", (os.environ["E2E_TOTP_SECRET"],))
for name in ("alice", "bob", "carol"):                       # password-only accounts, one per spec
    auth.create_user(conn, name, f"{name} passphrase 123")

# carol gets 120 expenses so the list needs "Load more"
carol = conn.execute("SELECT id FROM users WHERE username = 'carol'").fetchone()[0]
food = conn.execute("INSERT INTO categories (name, user_id) VALUES ('Food', ?)", (carol,)).lastrowid
rent = conn.execute("INSERT INTO categories (name, user_id) VALUES ('Rent', ?)", (carol,)).lastrowid
random.seed(1)
for i in range(114):
    conn.execute("""INSERT INTO expenses (title, price_minor, category_id, spent_on, user_id, currency, iqd_per_usd)
                    VALUES ('Groceries', ?, ?, ?, ?, 'USD', 1500)""",
                 (random.randint(100, 5000), food, f"2026-{6 + i // 23:02d}-{1 + i % 23:02d}", carol))
for m in range(6, 12):
    conn.execute("""INSERT INTO expenses (title, price_minor, category_id, spent_on, user_id, currency, iqd_per_usd)
                    VALUES ('Rent', 45000, ?, ?, ?, 'USD', 1500)""", (rent, f"2026-{m:02d}-01", carol))
conn.commit()
conn.close()

from main import app  # noqa: E402  (imported after the database exists)

uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("E2E_PORT", "8790")), log_level="warning")
