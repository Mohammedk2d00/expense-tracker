"""Security building blocks for the login: password hashing, two-factor codes, sessions, and lockout.

Everything here uses only Python's standard library, and every function takes an open sqlite3 connection,
so main.py (the web app) and manage.py (the command-line tool) share exactly the same rules.
"""
import base64
import hashlib
import hmac
import os
import re
import secrets
import struct
import threading
import time
from urllib.parse import quote

# ---------- passwords: scrypt, a deliberately slow, memory-hard hash ----------
# OWASP's recommended scrypt settings: each guess costs ~128 MB of memory and a noticeable fraction of a second,
# so a stolen database can't be brute-forced cheaply. The settings are stored inside each hash, so they can be
# raised later without breaking existing passwords. (Tests lower SCRYPT_N to stay fast.)
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**17, 8, 1
MIN_PASSWORD, MAX_PASSWORD = 12, 256
# Each hash needs ~128 MB. At most 2 run at once, so a flood of sign-in attempts queues up instead of
# exhausting the server's memory (the service is also capped with MemoryMax in systemd).
HASH_SLOTS = threading.BoundedSemaphore(2)
# A waiting hash holds one of the server's ~40 threads, so a flood would stall every page. Give up after this long.
HASH_WAIT = 2


class Busy(Exception):
    """Both hashing slots stayed taken for HASH_WAIT seconds (the web app answers 503 "try again")."""


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    if not HASH_SLOTS.acquire(timeout=HASH_WAIT):
        raise Busy()
    try:
        return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=256 * 1024 * 1024, dklen=32)
    finally:
        HASH_SLOTS.release()


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def hash_password(password: str) -> str:
    salt = os.urandom(16)  # a fresh random salt per password: equal passwords never get equal hashes
    key = _scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(key)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, key = stored.split("$")
        candidate = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, base64.b64decode(key))  # constant time: no clues from timing


_dummy_hash = None


def dummy_hash() -> str:
    """Checked against when the username doesn't exist, so an unknown user takes as long as a wrong password."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = hash_password(secrets.token_hex(16))
    return _dummy_hash


def password_problem(password: str) -> str | None:
    if len(password) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters."
    if len(password) > MAX_PASSWORD:
        return f"Use at most {MAX_PASSWORD} characters."
    return None


# ---------- two-factor codes: TOTP (RFC 6238), what Google Authenticator, Authy etc. use ----------
TOTP_PERIOD, TOTP_DIGITS = 30, 6


def new_totp_secret() -> str:
    return base64.b32encode(os.urandom(20)).decode()  # 160 random bits, the size RFC 4226 recommends


def totp_code(secret: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**TOTP_DIGITS).zfill(TOTP_DIGITS)


def verify_totp(secret: str, code: str, last_step: int, now: float | None = None) -> int | None:
    """Returns the time step the code belongs to, or None. Accepts one step of clock drift either way,
    and never a step at or before last_step, so a code that was already used can't be replayed."""
    current = int((now if now is not None else time.time()) // TOTP_PERIOD)
    for step in (current - 1, current, current + 1):
        if step > last_step and hmac.compare_digest(totp_code(secret, step), code):
            return step
    return None


def totp_uri(secret: str, username: str) -> str:
    label = quote(f"Expense Tracker:{username}")
    return f"otpauth://totp/{label}?secret={secret}&issuer=Expense%20Tracker&digits={TOTP_DIGITS}&period={TOTP_PERIOD}"


# ---------- users ----------

USERNAME_PATTERN = r"^[A-Za-z0-9._-]{3,32}$"


def create_user(conn, username: str, password: str, *, is_admin: bool = False, totp: bool = False) -> str | None:
    """Adds an account. With totp=True it returns the new 2FA secret (shown once, for the authenticator app).
    Admins always get 2FA."""
    if not re.match(USERNAME_PATTERN, username.strip()):
        raise ValueError("Username: 3-32 letters, digits, dots, dashes or underscores.")
    problem = password_problem(password)
    if problem:
        raise ValueError(problem)
    secret = new_totp_secret() if (totp or is_admin) else ""
    conn.execute("""INSERT INTO users (username, password_hash, totp_secret, totp_enabled, is_admin, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)""",
                 (username.strip(), hash_password(password), secret, int(bool(secret)), int(is_admin), int(time.time())))
    return secret or None


# ---------- sessions: a random token in a cookie; the database keeps only its SHA-256 ----------
SESSION_IDLE = 90 * 24 * 3600   # signed out after 90 days without using the app (owner: "don't sign me out")
COOKIE_AGE = 400 * 24 * 3600    # the browser keeps the cookie this long (browsers' own cap); renewed on every app start


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(conn, user_id: int, user_agent: str = "") -> str:
    token = secrets.token_urlsafe(32)  # 256 random bits: impossible to guess
    now = int(time.time())
    conn.execute("INSERT INTO sessions (token_hash, user_id, created_at, last_seen, user_agent) VALUES (?, ?, ?, ?, ?)",
                 (_token_hash(token), user_id, now, now, user_agent[:200]))
    return token  # only the cookie ever holds the real token; a leaked database can't be used to sign in


def session_user(conn, token: str | None):
    """The signed-in user for this cookie, or None. Expired sessions are deleted on sight."""
    if not token:
        return None
    key = _token_hash(token)
    row = conn.execute("""SELECT s.created_at, s.last_seen, s.confirmed_until, u.id, u.username, u.is_admin, u.totp_enabled,
                                 u.main_currency, u.rate_override FROM sessions s
                          JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?""", (key,)).fetchone()
    if row is None:
        return None
    now = int(time.time())
    if now - row["last_seen"] > SESSION_IDLE:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (key,))
        conn.commit()
        return None
    if now - row["last_seen"] > 60:  # refresh "last seen" at most once a minute, not on every request
        conn.execute("UPDATE sessions SET last_seen = ? WHERE token_hash = ?", (now, key))
        conn.commit()
    return row


CONFIRM_SECONDS = 5 * 60  # one fresh authenticator code unlocks admin actions for this long, on that session only


def confirm_session(conn, token: str) -> None:
    conn.execute("UPDATE sessions SET confirmed_until = ? WHERE token_hash = ?",
                 (int(time.time()) + CONFIRM_SECONDS, _token_hash(token)))


def end_session(conn, token: str | None) -> None:
    if token:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def end_other_sessions(conn, user_id: int, keep_token: str | None = None) -> None:
    conn.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
                 (user_id, _token_hash(keep_token) if keep_token else ""))


# ---------- lockout: from the 3rd failed sign-in in a row, each try must wait 1, 2, 4, 8 ... up to 900 seconds ----------
# Counted per username (typed names, even ones that don't exist), so one person's typos never lock anyone else out.
FREE_TRIES, MAX_LOCK = 3, 15 * 60


def _lock_key(username: str) -> str:
    return username.strip().lower()[:64]


def start_attempt(conn, username: str) -> int:
    """Counts an attempt as failed BEFORE the slow password check, so guesses sent in parallel can't all slip past
    the lockout; record_success clears it when the attempt turns out right. Returns the seconds still to wait
    (0 = go ahead). Commits, so call it before any other change on this connection."""
    key, now = _lock_key(username), int(time.time())
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")  # takes the write lock: no other attempt reads the counter until we commit
    row = conn.execute("SELECT failures, locked_until FROM login_attempts WHERE username = ?", (key,)).fetchone()
    if row and row["locked_until"] > now:
        conn.commit()
        return row["locked_until"] - now
    failures = (row["failures"] if row else 0) + 1
    wait = min(2 ** (failures - FREE_TRIES), MAX_LOCK) if failures >= FREE_TRIES else 0
    conn.execute("""INSERT INTO login_attempts (username, failures, locked_until) VALUES (?, ?, ?)
                    ON CONFLICT(username) DO UPDATE SET failures = excluded.failures, locked_until = excluded.locked_until""",
                 (key, failures, now + wait))
    conn.commit()
    return 0


def record_success(conn, username: str) -> None:
    conn.execute("DELETE FROM login_attempts WHERE username = ?", (_lock_key(username),))


# ---------- audit trail shown on the Settings page ----------

def log_event(conn, event: str, ip: str = "", user_agent: str = "", user_id: int | None = None) -> None:
    conn.execute("INSERT INTO auth_events (at, event, ip, user_agent, user_id) VALUES (?, ?, ?, ?, ?)",
                 (int(time.time()), event, ip[:64], user_agent[:200], user_id))
    # keep the last 1000 per person (and 1000 for unknown usernames), so a flood of failed sign-ins with made-up
    # names can't push anyone's real history out. IS also matches NULL.
    conn.execute("""DELETE FROM auth_events WHERE user_id IS ? AND id NOT IN
                    (SELECT id FROM auth_events WHERE user_id IS ? ORDER BY id DESC LIMIT 1000)""", (user_id, user_id))
