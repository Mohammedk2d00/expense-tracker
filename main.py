# tools that python can use, and they dont exist by default in python
from fastapi import Depends, FastAPI
from starlette.routing import Route
import sqlite3

from app import connector
from app.config import DOCS
from app.db import run_migrations
from app.routers import budgets, categories, currency, expenses, goals, incomes, login, recurring, reports, users
import auth
from app.security import CompressPagesOnly, hashing_busy, integrity_error, require_auth, security_middleware
from app.web import mount_frontend

# create the web app. everytime fast api runs, it search for this variable, and it can create also other routes using it.
app = FastAPI(dependencies=[Depends(require_auth)], lifespan=connector.lifespan,
              docs_url="/docs" if DOCS else None, redoc_url=None, openapi_url="/openapi.json" if DOCS else None)
app.middleware("http")(security_middleware)
app.exception_handler(sqlite3.IntegrityError)(integrity_error)
app.exception_handler(auth.Busy)(hashing_busy)
app.add_middleware(CompressPagesOnly)

# every part of the API; the order inside each router matters (e.g. /api/expenses/summary before /{expense_id})
for area in (expenses, reports, categories, budgets, incomes, goals, recurring, currency, login, users):
    app.include_router(area.router)
app.include_router(connector.router)
# the Claude app's read-only connector: checks its own key (connector_app), not the session cookie
app.router.routes.append(Route(connector.PATH, connector.connector_app, methods=["POST"]))  # stateless: no GET stream, no sessions to DELETE

run_migrations()
mount_frontend(app)  # last, so /api and /docs win over the React app's catch-all
