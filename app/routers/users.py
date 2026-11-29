"""People (admin only): create accounts, reset passwords or 2FA, delete."""

from contextlib import closing
import sqlite3

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Request
from fastapi import Response

import auth
from app.common import load_user
from app.db import get_conn
from app.models import NewPasswordIn, NewUserIn, UserOut
from app.routers.login import client_info
from app.security import AdminUser, ConfirmedAdmin

router = APIRouter()


# ---------- people (admin only): accounts are created by the admin, never by public sign-up ----------

def other_user_or_404(conn, admin, user_id):
    row = load_user(conn, user_id)
    if row is None or row["id"] == admin["id"] or row["is_admin"]:
        raise HTTPException(status_code=404, detail="User not found")  # the admin account is managed with manage.py
    return row


@router.get("/api/users", response_model=list[UserOut])
def api_list_users(admin: AdminUser):
    with closing(get_conn()) as conn:
        return [dict(r) for r in conn.execute("SELECT id, username, is_admin, totp_enabled, created_at FROM users ORDER BY id")]


@router.post("/api/users", response_model=UserOut, status_code=201)
def api_create_user(admin: ConfirmedAdmin, body: NewUserIn, request: Request):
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
@router.post("/api/users/{user_id}/password", status_code=204)
def api_reset_user_password(admin: ConfirmedAdmin, user_id: int, body: NewPasswordIn, request: Request):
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
@router.post("/api/users/{user_id}/reset-2fa", status_code=204)
def api_reset_user_2fa(admin: ConfirmedAdmin, user_id: int, request: Request):
    with closing(get_conn()) as conn:
        row = other_user_or_404(conn, admin, user_id)
        conn.execute("UPDATE users SET totp_enabled = 0, totp_secret = '', totp_pending = NULL, totp_last_step = 0 WHERE id = ?",
                     (row["id"],))
        auth.end_other_sessions(conn, row["id"])
        auth.log_event(conn, "2fa_reset_by_admin", *client_info(request), user_id=row["id"])
        conn.commit()
    return Response(status_code=204)


# deletes the account and everything it owns (categories, budgets, expenses, income, sessions)
@router.delete("/api/users/{user_id}", status_code=204)
def api_delete_user(admin: ConfirmedAdmin, user_id: int, request: Request):
    with closing(get_conn()) as conn:
        row = other_user_or_404(conn, admin, user_id)
        conn.execute("DELETE FROM users WHERE id = ?", (row["id"],))
        auth.log_event(conn, f"deleted_user:{row['username']}", *client_info(request), user_id=admin["id"])
        conn.commit()
    return Response(status_code=204)
