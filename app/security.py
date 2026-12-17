"""Who may call what: the sign-in check that runs before every route, security headers, compression."""

from contextlib import closing
from typing import Annotated
from urllib.parse import urlsplit
import sqlite3
import time

from fastapi import Depends
from fastapi import HTTPException
from fastapi import Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

import auth
from app.config import MAX_BODY, PUBLIC_PATHS, SESSION_COOKIE
from app.db import get_conn


def require_auth(request: Request):
    """Runs before every route (see FastAPI(dependencies=...) below), so a new route is protected by default."""
    if request.url.path in PUBLIC_PATHS:
        return
    with closing(get_conn()) as conn:
        user = auth.session_user(conn, request.cookies.get(SESSION_COOKIE))
    if user is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    request.state.user = user


def current_user(request: Request, _: None = Depends(require_auth)):
    return request.state.user


def require_admin(request: Request, _: None = Depends(require_auth)):
    if not request.state.user["is_admin"]:
        raise HTTPException(status_code=403, detail="Only the admin can do this")
    return request.state.user


def require_confirmed_admin(request: Request, admin: sqlite3.Row = Depends(require_admin)):
    """Admin actions that change accounts need a fresh authenticator code (POST /api/auth/confirm) within the last
    few minutes, so a stolen or forgotten-open session alone can't create, reset or delete people."""
    if admin["confirmed_until"] <= time.time():
        raise HTTPException(status_code=403, detail="Confirm with a code from your authenticator app",
                            headers={"X-Confirm-Required": "1"})
    return admin


CurrentUser = Annotated[sqlite3.Row, Depends(current_user)]
AdminUser = Annotated[sqlite3.Row, Depends(require_admin)]
ConfirmedAdmin = Annotated[sqlite3.Row, Depends(require_confirmed_admin)]


# Headers that tell the browser to lock the page down: only load our own scripts and styles, never show the app
# inside another site's frame, don't guess file types, don't leak the URL to other sites.
SECURITY_HEADERS = {
    "Content-Security-Policy": ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
                                "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
                                "frame-ancestors 'none'; form-action 'self'"),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


async def security_middleware(request: Request, call_next):
    # Cross-site request forgery guard (on top of the SameSite=Strict cookie): a change sent from a page on
    # another site carries that site's Origin header, so refuse it.
    # refuse oversized bodies up front (the reverse proxy used to do this; now the app does it itself)
    if int(request.headers.get("content-length") or 0) > MAX_BODY:
        return JSONResponse({"detail": "Request too large"}, status_code=413)
    # /mcp is exempt: it never uses the cookie (its key comes in a header), so a forged cross-site request gains nothing
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path != "/mcp":
        origin = request.headers.get("origin")
        host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
        if origin and urlsplit(origin).hostname != urlsplit(f"//{host}").hostname:
            return JSONResponse({"detail": "Cross-site request blocked"}, status_code=403)
    response = await call_next(request)
    response.headers.update(SECURITY_HEADERS)
    if request.url.path.startswith("/api/") or request.url.path == "/mcp":
        response.headers["Cache-Control"] = "no-store"  # money data never sits in a browser or proxy cache
    return response


# One place for every database rule break: duplicate category name, unknown category_id,
# deleting a category that still has expenses. Answer 409 (conflict) instead of crashing with 500.
def integrity_error(request: Request, exc: sqlite3.IntegrityError):
    return JSONResponse({"detail": f"Not saved: {exc}"}, status_code=409)


def hashing_busy(request: Request, exc: auth.Busy):
    return JSONResponse({"detail": "The server is busy. Try again in a few seconds."}, status_code=503,
                        headers={"Retry-After": "5"})


class CompressPagesOnly:
    """gzip for the page and its files, never for /api: API answers can hold secrets (e.g. the 2FA set-up key),
    and compressing secrets next to attacker-chosen text can leak them through the size (the BREACH attack)."""
    def __init__(self, app):
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=1000)

    async def __call__(self, scope, receive, send):
        api = scope["type"] == "http" and (scope["path"].startswith("/api/") or scope["path"] == "/mcp")
        await (self.app if api else self.gzip)(scope, receive, send)
