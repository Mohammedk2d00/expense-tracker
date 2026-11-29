"""Account tools, run on the server (there is no sign-up page on the website):

    python manage.py create-user     make the owner account and set up the authenticator app
    python manage.py reset-password  set a new password (signs out every device)
    python manage.py reset-2fa       new authenticator QR code, e.g. after losing the phone (signs out every device)
    python manage.py sign-out-all    end every session
    python manage.py unlock          clear the failed-login lockout

Uses the same database as the app: set DB_PATH like the service does, e.g.
    DB_PATH=/path/to/tracker.db python manage.py create-user
"""
import getpass
import sys

import segno

import auth
import main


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
            conn.execute("UPDATE users SET totp_last_step = ? WHERE id = ?", (step, user_id))
            return
        print("That code doesn't match. Check the phone's clock is automatic and try the next code.")


def get_user(conn):
    user = conn.execute("SELECT * FROM users").fetchone()
    if user is None:
        sys.exit("No account yet. Run: python manage.py create-user")
    return user


def main_cli(command: str) -> None:
    conn = main.get_conn()
    print(f"Database: {main.DB_PATH}")
    if command == "create-user":
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
            sys.exit("An account already exists. Use reset-password or reset-2fa.")
        username = input("Username: ").strip()
        if not username:
            sys.exit("A username is needed.")
        secret = auth.create_user(conn, username, ask_password())
        user_id = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()[0]
        show_and_confirm_2fa(conn, user_id, username, secret)
        auth.log_event(conn, "account_created", "server")
        print(f"\nDone. Sign in as '{username}' with your password and a code from the app.")
    elif command == "reset-password":
        user = get_user(conn)
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (auth.hash_password(ask_password()), user["id"]))
        auth.end_other_sessions(conn, user["id"])
        auth.log_event(conn, "password_reset", "server")
        print("Password changed. Every device has been signed out.")
    elif command == "reset-2fa":
        user = get_user(conn)
        secret = auth.new_totp_secret()
        conn.execute("UPDATE users SET totp_secret = ?, totp_last_step = 0 WHERE id = ?", (secret, user["id"]))
        show_and_confirm_2fa(conn, user["id"], user["username"], secret)
        auth.end_other_sessions(conn, user["id"])
        auth.log_event(conn, "2fa_reset", "server")
        print("New authenticator set up. Every device has been signed out; the old app entry no longer works.")
    elif command == "sign-out-all":
        conn.execute("DELETE FROM sessions")
        auth.log_event(conn, "signed_out_everywhere", "server")
        print("Every device has been signed out.")
    elif command == "unlock":
        auth.record_success(conn)
        print("Lockout cleared.")
    else:
        sys.exit(__doc__)
    conn.commit()
    conn.close()


if __name__ == "__main__":
    main_cli(sys.argv[1] if len(sys.argv) > 1 else "")
