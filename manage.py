"""Account tools, run on the server (there is no sign-up page on the website):

    python manage.py create-user                first account = the admin (2FA required); later ones = normal people
    python manage.py reset-password [username]  set a new password (signs that person out everywhere)
    python manage.py reset-2fa [username]       new authenticator QR code, e.g. after losing the phone
    python manage.py sign-out-all               end every session of every person
    python manage.py unlock                     clear every failed-login lockout
(Normal accounts can also be created and managed by the admin on the website's Settings page.)

Uses the same database as the app: set DB_PATH like the service does, e.g.
    DB_PATH=/path/to/tracker.db python manage.py create-user
"""
import getpass
import sqlite3
import sys

import segno

import auth
from app import db


def ask_password() -> str:
    while True:
        password = getpass.getpass("New password (12+ characters, a passphrase is best): ")
        problem = auth.password_problem(password)
        if problem:
            print(problem)
        elif getpass.getpass("Same password again: ") != password:
            print("They don't match, try again.")
        else:
            return password


def show_and_confirm_2fa(conn, user_id: int, username: str, secret: str) -> None:
    print("\nScan this with your authenticator app (Google Authenticator, Authy, 1Password, ...):\n")
    segno.make(auth.totp_uri(secret, username), error="m").terminal(compact=True)
    print(f"\nCan't scan? Type this key into the app instead: {secret}\n")
    while True:
        code = input("Enter the 6-digit code the app shows now: ").strip()
        step = auth.verify_totp(secret, code, last_step=0)
        if step:
            conn.execute("UPDATE users SET totp_secret = ?, totp_enabled = 1, totp_pending = NULL, totp_last_step = ? WHERE id = ?",
                         (secret, step, user_id))
            return
        print("That code doesn't match. Check the phone's clock is automatic and try the next code.")


def get_user(conn, username: str | None):
    if username is None:
        rows = conn.execute("SELECT * FROM users").fetchall()
        if len(rows) > 1:
            sys.exit("Several accounts exist; say which: " + ", ".join(r["username"] for r in rows))
        user = rows[0] if rows else None
    else:
        user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if user is None:
        sys.exit("No such account. Accounts are created with: python manage.py create-user")
    return user


def main_cli(command: str, username: str | None = None) -> None:
    db.run_migrations()  # a fresh database gets its tables before the first account
    conn = db.get_conn()
    print(f"Database: {db.DB_PATH}")
    if command == "create-user":
        first = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
        print("This will be the ADMIN account (2FA required)." if first else "This will be a normal account.")
        username = input("Username: ").strip()
        try:
            secret = auth.create_user(conn, username, ask_password(), is_admin=first)
        except ValueError as e:
            sys.exit(str(e))
        except sqlite3.IntegrityError:
            sys.exit(f"The username '{username}' is taken.")
        user_id = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()[0]
        if first or input("Set up an authenticator app for this account now? [y/N] ").strip().lower() == "y":
            show_and_confirm_2fa(conn, user_id, username, secret or auth.new_totp_secret())
        auth.log_event(conn, "account_created", "server", user_id=user_id)
        print(f"\nDone. '{username}' can sign in now.")
    elif command == "reset-password":
        user = get_user(conn, username)
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (auth.hash_password(ask_password()), user["id"]))
        auth.end_other_sessions(conn, user["id"])
        auth.record_success(conn, user["username"])
        auth.log_event(conn, "password_reset", "server", user_id=user["id"])
        print("Password changed. Every device has been signed out.")
    elif command == "reset-2fa":
        user = get_user(conn, username)
        show_and_confirm_2fa(conn, user["id"], user["username"], auth.new_totp_secret())
        auth.end_other_sessions(conn, user["id"])
        auth.log_event(conn, "2fa_reset", "server", user_id=user["id"])
        print("New authenticator set up. Every device has been signed out; the old app entry no longer works.")
    elif command == "sign-out-all":
        conn.execute("DELETE FROM sessions")
        auth.log_event(conn, "signed_out_everywhere", "server")
        print("Every device has been signed out.")
    elif command == "unlock":
        conn.execute("DELETE FROM login_attempts")
        print("Every lockout cleared.")
    else:
        sys.exit(__doc__)
    conn.commit()
    conn.close()


if __name__ == "__main__":
    main_cli(sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2] if len(sys.argv) > 2 else None)
