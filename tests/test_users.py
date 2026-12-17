# More people: each account owns its own data; 2FA is optional except for the admin; the admin manages accounts.
import sqlite3

from fastapi.testclient import TestClient

import auth
import main
from app import config, security, web
from app import db as database
from conftest import OWNER, PASSWORD, code_for, forget_used_codes

GUEST, GUEST_PW = "guest", "guest passphrase 123"


def new_browser():
    return TestClient(main.app, base_url="https://testserver", follow_redirects=False)


def add_guest(admin):
    response = admin.post("/api/users", json={"username": GUEST, "password": GUEST_PW})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def sign_in_guest():
    b = new_browser()
    assert b.post("/api/auth/login", json={"username": GUEST, "password": GUEST_PW}).status_code == 200
    return b


def seed(c, name):
    cat = c.post("/api/categories", json={"name": "Food"}).json()["id"]
    exp = c.post("/api/expenses", json={"title": f"{name} lunch", "price": 10, "category_id": cat, "spent_on": "2026-11-05"}).json()["id"]
    inc = c.post("/api/incomes", json={"title": f"{name} salary", "amount": 100, "received_on": "2026-11-01"}).json()["id"]
    c.put(f"/api/budgets/{cat}", json={"monthly_limit": 50})
    return cat, exp, inc


# --- accounts and optional 2FA ---

def test_new_person_signs_in_with_password_only(client):
    add_guest(client)
    guest = sign_in_guest()
    assert guest.get("/api/auth/me").json() == {"username": GUEST, "is_admin": False, "totp_enabled": False,
                                                "main_currency": "USD"}


def test_admin_still_needs_the_code(anon, owner_secret):
    assert anon.post("/api/auth/login", json={"username": OWNER, "password": PASSWORD}).status_code == 401


def test_only_admin_manages_people(client):
    add_guest(client)
    guest = sign_in_guest()
    for method, path in [("get", "/api/users"), ("post", "/api/users"), ("delete", "/api/users/1"),
                         ("post", "/api/users/1/password"), ("post", "/api/users/1/reset-2fa")]:
        assert getattr(guest, method)(path).status_code == 403, path


def test_create_user_rules(client):
    add_guest(client)
    assert client.post("/api/users", json={"username": "GUEST", "password": GUEST_PW}).status_code == 409   # taken
    assert client.post("/api/users", json={"username": "x", "password": GUEST_PW}).status_code == 422       # too short
    assert client.post("/api/users", json={"username": "bob smith", "password": GUEST_PW}).status_code == 422
    assert client.post("/api/users", json={"username": "bob", "password": "short"}).status_code == 422
    assert [u["username"] for u in client.get("/api/users").json()] == [OWNER, GUEST]


def test_admin_cannot_target_itself(client):
    admin_id = client.get("/api/users").json()[0]["id"]
    assert client.delete(f"/api/users/{admin_id}").status_code == 404
    assert client.post(f"/api/users/{admin_id}/reset-2fa").status_code == 404


def test_turn_2fa_on_and_off(client):
    add_guest(client)
    guest = sign_in_guest()
    setup = guest.post("/api/auth/2fa/setup").json()
    assert setup["qr"].startswith("data:image/svg+xml") and setup["secret"] in setup["uri"]
    assert guest.post("/api/auth/2fa/enable", json={"code": "000000" if code_for(setup["secret"]) != "000000" else "111111"}).status_code == 400
    assert guest.post("/api/auth/2fa/enable", json={"code": code_for(setup["secret"])}).status_code == 204
    assert guest.get("/api/auth/me").json()["totp_enabled"] is True
    # from now on the password alone isn't enough
    b = new_browser()
    assert b.post("/api/auth/login", json={"username": GUEST, "password": GUEST_PW}).status_code == 401
    assert b.post("/api/auth/login", json={"username": GUEST, "password": GUEST_PW, "code": code_for(setup["secret"], 1)}).status_code == 200
    # switching it off needs password + a fresh code
    assert guest.post("/api/auth/2fa/disable", json={"password": GUEST_PW}).status_code == 401
    with database.get_conn() as conn:
        conn.execute("UPDATE users SET totp_last_step = 0 WHERE username = ?", (GUEST,))
        conn.execute("DELETE FROM login_attempts")
    assert guest.post("/api/auth/2fa/disable", json={"password": GUEST_PW, "code": code_for(setup["secret"])}).status_code == 204
    assert new_browser().post("/api/auth/login", json={"username": GUEST, "password": GUEST_PW}).status_code == 200


def test_admin_must_keep_2fa(client, owner_secret):
    r = client.post("/api/auth/2fa/disable", json={"password": PASSWORD, "code": code_for(owner_secret, 1)})
    assert r.status_code == 403


def test_admin_resets_password_and_2fa(client):
    guest_id = add_guest(client)
    guest = sign_in_guest()
    assert client.post(f"/api/users/{guest_id}/password", json={"password": "a whole new phrase"}).status_code == 204
    assert guest.get("/api/auth/me").status_code == 401                    # their devices are signed out
    b = new_browser()
    assert b.post("/api/auth/login", json={"username": GUEST, "password": "a whole new phrase"}).status_code == 200
    secret = b.post("/api/auth/2fa/setup").json()["secret"]
    b.post("/api/auth/2fa/enable", json={"code": code_for(secret)})
    assert client.post(f"/api/users/{guest_id}/reset-2fa").status_code == 204
    assert new_browser().post("/api/auth/login", json={"username": GUEST, "password": "a whole new phrase"}).status_code == 200


def test_deleting_a_person_deletes_their_data(client):
    guest_id = add_guest(client)
    guest = sign_in_guest()
    seed(guest, "guest")
    seed(client, "owner")
    assert client.delete(f"/api/users/{guest_id}").status_code == 204
    assert guest.get("/api/auth/me").status_code == 401
    db = sqlite3.connect(database.DB_PATH)
    for table in ["expenses", "incomes", "categories", "sessions"]:
        assert db.execute(f"SELECT COUNT(*) FROM {table} WHERE user_id = ?", (guest_id,)).fetchone()[0] == 0, table
    assert db.execute("SELECT COUNT(*) FROM budgets").fetchone()[0] == 1   # only the owner's budget is left
    assert len(client.get("/api/expenses").json()) == 1                    # the owner's data is untouched


# --- nobody sees or touches anyone else's data ---

def test_data_is_private_per_person(client):
    add_guest(client)
    guest = sign_in_guest()
    cat, exp, inc = seed(client, "owner")
    seed(guest, "guest")                                                   # both can have a "Food" category

    assert [e["title"] for e in guest.get("/api/expenses").json()] == ["guest lunch"]
    assert [i["title"] for i in guest.get("/api/incomes").json()] == ["guest salary"]
    assert len(guest.get("/api/categories").json()) == 1
    assert len(guest.get("/api/budgets").json()) == 1
    report = guest.get("/api/reports/monthly?month=2026-11").json()
    assert (report["total"], report["income"], len(report["categories"])) == (10, 100, 1)
    assert guest.get("/api/reports/monthly?month=2026-12").json()["carried"] == 90     # only the guest's own leftover
    assert [e["event"] for e in guest.get("/api/auth/activity").json()] == ["sign_in"]

    # the owner's ids, used by the guest: all "not found", and nothing changes
    expense = {"title": "hijack", "price": 1, "category_id": cat, "spent_on": "2026-11-05"}
    assert guest.get(f"/api/expenses/{exp}").status_code == 404
    assert guest.put(f"/api/expenses/{exp}", json=expense).status_code == 404
    assert guest.delete(f"/api/expenses/{exp}").status_code == 404
    assert guest.post("/api/expenses", json=expense).status_code == 404       # can't file into someone's category
    owner_fund = client.post("/api/categories", json={"name": "Fund", "kind": "savings"}).json()["id"]
    guest_cat = guest.get("/api/categories").json()[0]["id"]
    assert guest.post("/api/expenses", json={**expense, "category_id": guest_cat, "paid_from": owner_fund}).status_code == 404
    assert guest.get(f"/api/incomes/{inc}").status_code == 404
    assert guest.put(f"/api/incomes/{inc}", json={"title": "x", "amount": 1, "received_on": "2026-11-01"}).status_code == 404
    assert guest.delete(f"/api/incomes/{inc}").status_code == 404
    assert guest.delete(f"/api/categories/{cat}").status_code == 404
    assert guest.put(f"/api/budgets/{cat}", json={"monthly_limit": 1}).status_code == 404
    assert [e["title"] for e in client.get("/api/expenses").json()] == ["owner lunch"]
    assert client.get("/api/budgets").json()[0]["monthly_limit"] == 50


def test_lockout_is_per_person(client, owner_secret):
    add_guest(client)
    b = new_browser()
    for _ in range(4):
        b.post("/api/auth/login", json={"username": GUEST, "password": "wrong password!!"})
    assert b.post("/api/auth/login", json={"username": GUEST, "password": GUEST_PW}).status_code == 429
    forget_used_codes()
    owner = new_browser()                                                  # the owner isn't locked out by it
    assert owner.post("/api/auth/login", json={"username": OWNER, "password": PASSWORD,
                                               "code": code_for(owner_secret, 1)}).status_code == 200


def test_migration_gives_existing_data_to_the_owner(tmp_path, monkeypatch):
    # a database as it was before this change (16 migrations), with one owner and some data
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "v16.db"))
    monkeypatch.setattr(auth, "SCRYPT_N", 2**4)
    all_migrations = database.MIGRATIONS
    monkeypatch.setattr(database, "MIGRATIONS", all_migrations[:16])
    database.run_migrations()
    db = sqlite3.connect(database.DB_PATH)
    db.execute("INSERT INTO users (username, password_hash, totp_secret, created_at) VALUES ('me', 'x', 'S', 0)")
    db.execute("INSERT INTO categories (name) VALUES ('Food')")
    db.execute("INSERT INTO expenses (title, price, category_id, spent_on) VALUES ('Pizza', 9, 1, '2026-11-01')")
    db.execute("INSERT INTO incomes (title, amount, received_on) VALUES ('Pay', 99, '2026-11-01')")
    db.execute("INSERT INTO budgets (category_id, monthly_limit) VALUES (1, 50)")
    db.commit()
    db.close()

    monkeypatch.setattr(database, "MIGRATIONS", all_migrations)
    database.run_migrations()
    db = sqlite3.connect(database.DB_PATH)
    assert db.execute("SELECT is_admin, totp_enabled FROM users").fetchone() == (1, 1)
    for table in ["categories", "expenses", "incomes"]:
        assert db.execute(f"SELECT user_id FROM {table}").fetchall() == [(1,)], table
    assert db.execute("SELECT category_id, limit_minor FROM budgets").fetchall() == [(1, 5000)]  # budget survived, in cents
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    db.execute("INSERT INTO users (username, password_hash, totp_secret, created_at) VALUES ('b', 'x', '', 0)")
    db.execute("INSERT INTO categories (name, user_id) VALUES ('Food', 2)")    # same name, other person: allowed


# --- admin actions need a fresh code ("sudo mode") ---

def test_admin_actions_need_a_recent_code(anon, owner_secret):
    b = new_browser()
    assert b.post("/api/auth/login", json={"username": OWNER, "password": PASSWORD,
                                           "code": code_for(owner_secret, -1)}).status_code == 200
    assert b.get("/api/users").status_code == 200                          # looking is fine
    r = b.post("/api/users", json={"username": GUEST, "password": GUEST_PW})
    assert r.status_code == 403 and r.headers["x-confirm-required"] == "1"  # changing needs a code
    assert b.post("/api/auth/confirm", json={"code": "000000" if code_for(owner_secret) != "000000" else "111111"}).status_code == 400
    assert b.post("/api/auth/confirm", json={"code": code_for(owner_secret)}).status_code == 204
    assert b.post("/api/users", json={"username": GUEST, "password": GUEST_PW}).status_code == 201
    assert b.post("/api/auth/confirm", json={"code": code_for(owner_secret)}).status_code == 400  # a code works once
    with database.get_conn() as conn:                                      # the 5 minutes run out
        conn.execute("UPDATE sessions SET confirmed_until = 0")
    assert b.delete("/api/users/2").status_code == 403


def test_confirmation_belongs_to_one_session(client, owner_secret):
    forget_used_codes()
    other = new_browser()                                                  # second device, signed in but not confirmed
    other.post("/api/auth/login", json={"username": OWNER, "password": PASSWORD, "code": code_for(owner_secret, -1)})
    assert other.post("/api/users", json={"username": GUEST, "password": GUEST_PW}).status_code == 403
    assert client.post("/api/users", json={"username": GUEST, "password": GUEST_PW}).status_code == 201
