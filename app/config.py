"""Settings read from the environment, plus fixed security limits."""

import os


# ---------- login settings ----------
# BASE_PATH: where the app lives behind the proxy ("/expenses" in production, "" locally); the session cookie
# is limited to that path. DOCS=0 hides /docs and /openapi.json in production, so strangers can't map the API.
BASE_PATH = os.environ.get("BASE_PATH", "").rstrip("/")
DOCS = os.environ.get("DOCS", "1") != "0"
# At the root of its own host the cookie gets the __Host- prefix: browsers then insist on Secure, Path=/ and no
# Domain, so it can never be set or read by another host or path. Under a path prefix only __Secure- is possible.
SESSION_COOKIE = "__Host-session" if not BASE_PATH else "__Secure-session"
MAX_BODY = 1024 * 1024  # 1 MB: no request to this app is anywhere near that
PUBLIC_PATHS = {"/api/auth/login", "/api/auth/logout"}  # everything else under /api needs a signed-in user
