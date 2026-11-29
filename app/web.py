"""Serves the built React app (frontend/dist)."""

from pathlib import Path

from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException


# ---------- React app: the built files from frontend/dist (run "npm run build" in frontend/) ----------

class SPAStaticFiles(StaticFiles):
    """Serves the built React app. Any other path that is not /api gets index.html,
    so a refresh on /reports or /expenses/3/edit still loads the app and React Router shows the page."""
    async def get_response(self, path, scope):
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or path.startswith("api"):
                raise
            response = await super().get_response("index.html", scope)
            path = "index.html"
        # Vite puts a content hash in every file name under assets/, so those can be cached for a year;
        # the page itself must always be re-checked so a new build is picked up straight away.
        response.headers["Cache-Control"] = ("public, max-age=31536000, immutable" if path.startswith("assets/")
                                             else "no-cache")
        return response


FRONTEND_DIST = Path(__file__).parent.parent / "frontend" / "dist"


def mount_frontend(app):
    if FRONTEND_DIST.is_dir():  # tests run without a build; mounted last so /api and /docs win
        app.mount("/", SPAStaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
