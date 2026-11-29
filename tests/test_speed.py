# WAL mode, indexes, compression and caching (step 4 of the improvements).
import sqlite3

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

import main
from app import config, security, web
from app import db as database


def test_database_uses_wal(anon):
    db = sqlite3.connect(database.DB_PATH)
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_category_lookups_use_the_index(anon):
    db = sqlite3.connect(database.DB_PATH)
    plan = " ".join(r[-1] for r in db.execute("EXPLAIN QUERY PLAN SELECT 1 FROM expenses WHERE category_id = 1"))
    assert "idx_expenses_category" in plan


def test_pages_are_compressed_but_api_answers_are_not():
    big = "x" * 5000
    inner = FastAPI()
    inner.get("/assets/app.js")(lambda: PlainTextResponse(big))
    inner.get("/api/secret")(lambda: PlainTextResponse(big))
    c = TestClient(security.CompressPagesOnly(inner))
    page = c.get("/assets/app.js", headers={"Accept-Encoding": "gzip"})
    api = c.get("/api/secret", headers={"Accept-Encoding": "gzip"})
    assert page.headers.get("content-encoding") == "gzip" and page.text == big
    assert "content-encoding" not in api.headers and api.text == big


def test_cache_headers(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log(1)")
    (tmp_path / "index.html").write_text("<!doctype html>")
    site = FastAPI()
    site.mount("/", web.SPAStaticFiles(directory=tmp_path, html=True))
    c = TestClient(site)
    assert c.get("/assets/index-abc123.js").headers["cache-control"] == "public, max-age=31536000, immutable"
    page = c.get("/goals")                                   # an app route falls back to the page
    assert page.text == "<!doctype html>" and page.headers["cache-control"] == "no-cache"
    assert c.get("/").headers["cache-control"] == "no-cache"
