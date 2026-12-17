"""Signing in and out, password change, two-factor set-up, sign-in activity."""

from contextlib import closing

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Request
from fastapi import Response
import segno

import auth
from app.common import load_user
from app.config import BASE_PATH, SESSION_COOKIE
from app.db import get_conn
from app.models import AuthEvent, CodeIn, LoginIn, PasswordAndCodeIn, PasswordChangeIn
from app.security import CurrentUser

router = APIRouter()


def client_info(request: Request):
    # the first X-Forwarded-For address is the visitor as seen by the proxy; shown in the activity list only
    ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "")
    return ip, request.headers.get("user-agent", "")


def set_session_cookie(response: Response, token: str):
    # HttpOnly: page scripts can't read it. Secure: HTTPS only. SameSite=Strict: never sent from other sites' pages.
    response.set_cookie(SESSION_COOKIE, token, max_age=auth.COOKIE_AGE, path=f"{BASE_PATH}/",
                        secure=True, httponly=True, samesite="strict")


def honour_lockout(conn, username: str):
    """Counts this attempt (as a failure until it succeeds) or refuses it while the username is locked."""
    wait = auth.start_attempt(conn, username)
    if wait:
        raise HTTPException(status_code=429, detail=f"Too many failed attempts. Try again in {wait} seconds.",
                            headers={"Retry-After": str(wait)})


def check_password_and_code(conn, user, username: str, password: str, code: str | None, request: Request, event: str):
    """Shared by sign-in, password change and turning 2FA off: honours the lockout for this username, checks the
    password and (for people with 2FA on) the code, counts failures. The error never says which part was wrong."""
    honour_lockout(conn, username)
    password_ok = auth.verify_password(password, user["password_hash"] if user else auth.dummy_hash())
    step = None
    if user and password_ok and user["totp_enabled"]:
        step = auth.verify_totp(user["totp_secret"], code, user["totp_last_step"]) if code else None
        password_ok = step is not None
    if not (user and password_ok):
        auth.log_event(conn, f"{event}_failed", *client_info(request), user_id=user["id"] if user else None)
        conn.commit()
        raise HTTPException(status_code=401, detail="Wrong username, password or code")
    if step is not None:
        conn.execute("UPDATE users SET totp_last_step = ? WHERE id = ?", (step, user["id"]))  # this code is now used up
    auth.record_success(conn, username)


def me_out(user):
    return {"username": user["username"], "is_admin": bool(user["is_admin"]), "totp_enabled": bool(user["totp_enabled"]),
            "main_currency": user["main_currency"]}


@router.post("/api/auth/login")
def api_login(body: LoginIn, request: Request, response: Response):
    with closing(get_conn()) as conn:
        user = conn.execute("SELECT * FROM users WHERE username = ?", (body.username.strip(),)).fetchone()
        check_password_and_code(conn, user, body.username, body.password, body.code, request, "sign_in")
        token = auth.new_session(conn, user["id"], request.headers.get("user-agent", ""))
        auth.log_event(conn, "sign_in", *client_info(request), user_id=user["id"])
        conn.commit()
    set_session_cookie(response, token)
    return me_out(user)


@router.post("/api/auth/logout", status_code=204)
def api_logout(request: Request):
    with closing(get_conn()) as conn:
        auth.end_session(conn, request.cookies.get(SESSION_COOKIE))
        conn.commit()
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path=f"{BASE_PATH}/", secure=True, httponly=True, samesite="strict")
    return response


# the app asks this on every start: renew the cookie, so someone who keeps using the app is never signed out
@router.get("/api/auth/me")
def api_me(user: CurrentUser, request: Request, response: Response):
    set_session_cookie(response, request.cookies[SESSION_COOKIE])
    return me_out(user)


# sign out every device, including this one
@router.post("/api/auth/logout-all", status_code=204)
def api_logout_all(user: CurrentUser, request: Request):
    with closing(get_conn()) as conn:
        auth.end_other_sessions(conn, user["id"])
        auth.log_event(conn, "signed_out_everywhere", *client_info(request), user_id=user["id"])
        conn.commit()
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path=f"{BASE_PATH}/", secure=True, httponly=True, samesite="strict")
    return response


# needs the current password (and a fresh code if 2FA is on); every other device is signed out afterwards
@router.post("/api/auth/password", status_code=204)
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
@router.post("/api/auth/2fa/setup")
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
@router.post("/api/auth/2fa/enable", status_code=204)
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


@router.post("/api/auth/2fa/disable", status_code=204)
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


# a fresh authenticator code opens a few minutes of admin actions on this session ("sudo mode")
@router.post("/api/auth/confirm", status_code=204)
def api_confirm(user: CurrentUser, body: CodeIn, request: Request):
    with closing(get_conn()) as conn:
        row = load_user(conn, user["id"])
        if not row["totp_enabled"]:
            raise HTTPException(status_code=400, detail="Two-factor sign-in is off for this account")
        honour_lockout(conn, row["username"])
        step = auth.verify_totp(row["totp_secret"], body.code, row["totp_last_step"])
        if step is None:
            auth.log_event(conn, "confirm_failed", *client_info(request), user_id=row["id"])
            conn.commit()
            raise HTTPException(status_code=400, detail="That code doesn't match")
        conn.execute("UPDATE users SET totp_last_step = ? WHERE id = ?", (step, row["id"]))
        auth.record_success(conn, row["username"])
        auth.confirm_session(conn, request.cookies.get(SESSION_COOKIE))
        conn.commit()
    return Response(status_code=204)


@router.get("/api/auth/activity", response_model=list[AuthEvent])
def api_auth_activity(user: CurrentUser):
    with closing(get_conn()) as conn:
        return [dict(r) for r in conn.execute("""SELECT at, event, ip, user_agent FROM auth_events WHERE user_id = ?
                                                 ORDER BY id DESC LIMIT 20""", (user["id"],))]
