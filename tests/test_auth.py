# Login and security. Uses the fixtures in conftest.py: "anon" (not signed in), "client" (signed in as the owner).
import sqlite3
import time

from fastapi.testclient import TestClient

import auth
import main
from app import config, security, web
from app import db as database
from conftest import OWNER, PASSWORD, code_for, forget_used_codes

LOGIN = "/api/auth/login"


def login(c, secret, password=PASSWORD, username=OWNER, code=None):
    return c.post(LOGIN, json={"username": username, "password": password, "code": code or code_for(secret)})


# --- building blocks ---

def test_totp_matches_rfc_6238_test_vector():
    secret = auth.base64.b32encode(b"12345678901234567890").decode()
    assert auth.totp_code(secret, 59 // 30) == "287082"          # RFC 6238 appendix B, T=59s, last 6 digits
    assert auth.totp_code(secret, 1111111109 // 30) == "081804"


def test_password_hashing():
    h1, h2 = auth.hash_password("a long password!"), auth.hash_password("a long password!")
    assert h1 != h2 and h1.startswith("scrypt$")                  # random salt each time
    assert auth.verify_password("a long password!", h1)
    assert not auth.verify_password("a long password?", h1)
    assert not auth.verify_password("x", "garbage")


def test_short_password_refused(anon):
    with database.get_conn() as conn:
        try:
            auth.create_user(conn, "someone", "short")
            assert False, "should refuse"
        except ValueError as e:
            assert "12" in str(e)


# --- everything needs a session ---

def test_api_requires_sign_in(anon):
    for method, path in [("get", "/api/expenses"), ("get", "/api/reports/monthly"), ("get", "/api/auth/me"),
                         ("post", "/api/categories"), ("delete", "/api/expenses/1"), ("get", "/api/auth/activity")]:
        assert getattr(anon, method)(path).status_code == 401, path


def test_every_api_route_is_protected(anon):
    # a route added later without thinking about login is still protected
    for route in main.app.routes:
        path = getattr(route, "path", "")
        if path.startswith("/api/") and path not in config.PUBLIC_PATHS:
            for method in route.methods - {"HEAD"}:
                url = (path.replace("{expense_id}", "1").replace("{income_id}", "1").replace("{category_id}", "1")
                       .replace("{user_id}", "1"))
                assert anon.request(method, url).status_code == 401, f"{method} {path}"


# --- signing in ---

def test_sign_in_sets_a_locked_down_cookie(anon, owner_secret):
    response = login(anon, owner_secret)
    assert response.status_code == 200
    assert response.json() == {"username": OWNER, "is_admin": True, "totp_enabled": True, "main_currency": "USD"}
    cookie = response.headers["set-cookie"]
    for flag in ["__Host-session=", "HttpOnly", "Secure", "SameSite=strict", "Path=/", f"Max-Age={auth.COOKIE_AGE}"]:
        assert flag.lower() in cookie.lower(), flag
    assert "domain=" not in cookie.lower()                       # __Host- cookies must not name a domain
    assert anon.get("/api/auth/me").json()["username"] == OWNER


def test_wrong_details_all_get_the_same_answer(anon, owner_secret):
    answers = [login(anon, owner_secret, password="wrong password!!"),
               login(anon, owner_secret, code="000000" if code_for(owner_secret) != "000000" else "111111"),
               login(anon, owner_secret, username="nobody")]
    assert [r.status_code for r in answers] == [401, 401, 401]
    assert len({r.json()["detail"] for r in answers}) == 1          # never says which part was wrong
    assert anon.get("/api/auth/me").status_code == 401


def test_code_cannot_be_reused(anon, owner_secret):
    code = code_for(owner_secret)
    assert login(anon, owner_secret, code=code).status_code == 200
    anon.post("/api/auth/logout")
    assert login(anon, owner_secret, code=code).status_code == 401   # same code again: refused


def test_code_from_previous_period_still_accepted(anon, owner_secret):
    assert login(anon, owner_secret, code=code_for(owner_secret, -1)).status_code == 200  # phone clock a little behind


def test_lockout_after_repeated_failures(anon, owner_secret):
    for _ in range(3):
        login(anon, owner_secret, password="wrong password!!")
    blocked = login(anon, owner_secret)                                   # even the right details must wait now
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) >= 1
    with database.get_conn() as conn:                                          # wait out the lock
        conn.execute("UPDATE login_attempts SET locked_until = 0")
    assert login(anon, owner_secret).status_code == 200
    with database.get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM login_attempts").fetchone()[0] == 0  # success resets the counter


def test_parallel_guesses_cannot_skip_the_lockout(anon, owner_secret, monkeypatch):
    # 10 wrong passwords sent at the same moment: only the free tries may reach the (slow) password check
    import threading
    real = auth.hashlib.scrypt
    monkeypatch.setattr(auth.hashlib, "scrypt", lambda *a, **k: (time.sleep(0.2), real(*a, **k))[1])
    codes = []
    threads = [threading.Thread(target=lambda: codes.append(login(anon, owner_secret, password="wrong password!!").status_code))
               for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert codes.count(401) <= auth.FREE_TRIES and codes.count(429) == 10 - codes.count(401)


def test_bad_code_format_rejected(anon, owner_secret):
    assert login(anon, owner_secret, code="12ab56").status_code == 422


# --- sessions ---

def test_sign_out_kills_the_session(client):
    token = client.cookies.get(config.SESSION_COOKIE)
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.set(config.SESSION_COOKIE, token)                         # replaying the old cookie
    assert client.get("/api/auth/me").status_code == 401


def test_database_never_stores_the_raw_token(client):
    token = client.cookies.get(config.SESSION_COOKIE)
    dump = "\n".join(sqlite3.connect(database.DB_PATH).iterdump())
    assert token not in dump


def test_idle_and_absolute_expiry(client):
    with database.get_conn() as conn:
        conn.execute("UPDATE sessions SET last_seen = ?", (int(time.time()) - auth.SESSION_IDLE - 1,))
    assert client.get("/api/auth/me").status_code == 401


def test_no_absolute_expiry_and_cookie_renewed(client):
    with database.get_conn() as conn:  # signed in a year ago, used yesterday: still signed in
        conn.execute("UPDATE sessions SET created_at = ?, last_seen = ?", (int(time.time()) - 365 * 86400,
                                                                          int(time.time()) - 86400))
    r = client.get("/api/auth/me")
    assert r.status_code == 200
    assert f"Max-Age={auth.COOKIE_AGE}" in r.headers["set-cookie"] and "HttpOnly" in r.headers["set-cookie"]


def test_sign_out_everywhere(client, owner_secret):
    forget_used_codes()
    other = TestClient(main.app, base_url="https://testserver")
    login(other, owner_secret, code=code_for(owner_secret, 1))            # a second device (next code)
    assert other.get("/api/auth/me").status_code == 200
    assert client.post("/api/auth/logout-all").status_code == 204
    assert other.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me").status_code == 401


def test_change_password(client, owner_secret):
    other = TestClient(main.app, base_url="https://testserver")
    login(other, owner_secret, code=code_for(owner_secret, 1))
    bad = client.post("/api/auth/password", json={"current_password": "wrong password!!", "new_password": "x" * 12,
                                                  "code": code_for(owner_secret)})
    assert bad.status_code == 401
    weak = client.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "short",
                                                   "code": code_for(owner_secret)})
    assert weak.status_code == 422
    with database.get_conn() as conn:
        conn.execute("UPDATE users SET totp_last_step = 0")               # let the test reuse this period's code
    ok = client.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "a brand new passphrase",
                                                 "code": code_for(owner_secret)})
    assert ok.status_code == 204
    assert client.get("/api/auth/me").status_code == 200                  # this device stays signed in
    assert other.get("/api/auth/me").status_code == 401                   # every other device is signed out


def test_activity_log(client, owner_secret):
    events = [e["event"] for e in client.get("/api/auth/activity").json()]
    assert events[0] == "sign_in"


def test_strangers_cannot_flush_the_activity_log(client):
    # failed sign-ins with made-up usernames (user_id NULL) must not push the owner's own events out
    with database.get_conn() as conn:
        for _ in range(1005):
            auth.log_event(conn, "sign_in_failed")
        assert conn.execute("SELECT COUNT(*) FROM auth_events WHERE user_id IS NULL").fetchone()[0] == 1000
    assert "sign_in" in [e["event"] for e in client.get("/api/auth/activity").json()]


# --- browser-level protections ---

def test_cross_site_changes_blocked(client):
    evil = client.post("/api/categories", json={"name": "x"}, headers={"Origin": "https://evil.example"})
    assert evil.status_code == 403
    same = client.post("/api/categories", json={"name": "x"}, headers={"Origin": "https://testserver"})
    assert same.status_code == 201


def test_security_headers(anon):
    headers = anon.get("/api/auth/me").headers
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert "script-src 'self'" in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["cache-control"] == "no-store"


def test_password_hashing_is_capped_at_two_at_a_time(monkeypatch):
    # a flood of sign-ins must queue, not run 40 memory-hungry hashes at once
    import threading
    running, peak, lock = 0, 0, threading.Lock()
    real = auth.hashlib.scrypt

    def slow_scrypt(*args, **kwargs):
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        time.sleep(0.05)
        with lock:
            running -= 1
        return real(*args, **kwargs)

    monkeypatch.setattr(auth.hashlib, "scrypt", slow_scrypt)
    threads = [threading.Thread(target=auth.hash_password, args=("a long password!",)) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak <= 2


def test_sign_in_flood_answers_busy_instead_of_queueing(anon, owner_secret, monkeypatch):
    # both hashing slots taken (a flood in progress): a sign-in gives up quickly instead of holding a server thread
    monkeypatch.setattr(auth, "HASH_WAIT", 0.1)
    for _ in range(2):
        auth.HASH_SLOTS.acquire()
    try:
        r = login(anon, owner_secret)
    finally:
        for _ in range(2):
            auth.HASH_SLOTS.release()
    assert r.status_code == 503 and r.headers["retry-after"]


def test_oversized_requests_refused(client):
    big = '{"name": "' + "x" * (config.MAX_BODY + 10) + '"}'
    r = client.post("/api/categories", content=big, headers={"Content-Type": "application/json"})
    assert r.status_code == 413
