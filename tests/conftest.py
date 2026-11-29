import os

# Must happen BEFORE "import main": main.py runs the migrations as soon as it is imported.
# ":memory:" is a throwaway in-memory database, so importing main never touches tracker.db.
os.environ["DB_PATH"] = ":memory:"

import time

import pytest
from fastapi.testclient import TestClient

import auth
import main
from app import config, security, web
from app import db as database
import rates

OWNER, PASSWORD = "owner", "correct horse battery staple"


# A fixture is setup code pytest runs before each test that asks for it by name.
# Any test with an "anon" parameter gets a fresh, empty database and a fake browser that is NOT signed in.
@pytest.fixture
def anon(tmp_path, monkeypatch):
    # tmp_path = a new empty folder pytest creates for this one test
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(auth, "SCRYPT_N", 2**4)  # real hashing is deliberately slow; tests use a tiny cost
    monkeypatch.setattr(rates, "fetch_live", lambda: (1500.0, "test", "2026-11-29"))  # never call the real rate APIs
    database.run_migrations()
    # TestClient sends requests straight to the app, no server needed. https:// because the session cookie
    # is Secure (HTTPS only). follow_redirects=False so tests can check a redirect itself.
    return TestClient(main.app, base_url="https://testserver", follow_redirects=False)


@pytest.fixture
def owner_secret(anon):
    """Creates the owner account; returns its 2FA secret."""
    with database.get_conn() as conn:
        secret = auth.create_user(conn, OWNER, PASSWORD, is_admin=True)
    return secret


def forget_used_codes():
    """Tests sign in several "devices" within one 30-second window; let them reuse codes (replay protection is
    tested separately)."""
    with database.get_conn() as conn:
        conn.execute("UPDATE users SET totp_last_step = 0")


def code_for(secret, offset=0):
    return auth.totp_code(secret, int(time.time() // auth.TOTP_PERIOD) + offset)


# Any test with a "client" parameter gets the same fresh database, already signed in as the owner.
@pytest.fixture
def client(anon, owner_secret):
    response = anon.post("/api/auth/login", json={"username": OWNER, "password": PASSWORD, "code": code_for(owner_secret)})
    assert response.status_code == 200, response.text
    # admin actions need a fresh code ("sudo mode"); the next code is used because the first is spent
    assert anon.post("/api/auth/confirm", json={"code": code_for(owner_secret, 1)}).status_code == 204
    return anon
