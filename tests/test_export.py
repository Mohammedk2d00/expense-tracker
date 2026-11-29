# CSV downloads of expenses and income.
import csv
import io

from fastapi.testclient import TestClient

import main
from test_currency import cat, earn, spend


def rows_of(response):
    assert response.headers["content-type"].startswith("text/csv")
    assert response.content.startswith("﻿".encode())            # UTF-8 marker for Excel
    return list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))


def test_expenses_export_follows_the_filters(client):
    food, fun = cat(client, "Food"), cat(client, "Fun")
    spend(client, food, 12.5, "USD", day="2026-11-03")
    spend(client, food, 25_000, "IQD", day="2026-11-04")
    spend(client, fun, 7, "USD", day="2026-11-05")
    r = client.get(f"/api/expenses/export.csv?category={food}")
    assert 'attachment; filename="expenses-' in r.headers["content-disposition"]
    assert rows_of(r) == [["date", "title", "category", "amount", "currency", "iqd_per_usd"],
                          ["2026-11-04", "x", "Food", "25000", "IQD", "1500.0"],
                          ["2026-11-03", "x", "Food", "12.50", "USD", "1500.0"]]


def test_income_export_and_arabic(client):
    client.post("/api/incomes", json={"title": "راتب", "amount": 1_750_000, "received_on": "2026-11-01", "currency": "IQD"})
    assert rows_of(client.get("/api/incomes/export.csv"))[1] == ["2026-11-01", "راتب", "1750000", "IQD", "1500.0"]


def test_formulas_are_neutralised(client):
    food = cat(client, "Food")
    for title in ["=HYPERLINK(\"http://evil\")", "+1", "-2", "@SUM(A1)", "normal"]:
        client.post("/api/expenses", json={"title": title, "price": 1, "category_id": food, "spent_on": "2026-11-01"})
    titles = [row[1] for row in rows_of(client.get("/api/expenses/export.csv"))[1:]]
    assert sorted(titles) == sorted(["'=HYPERLINK(\"http://evil\")", "'+1", "'-2", "'@SUM(A1)", "normal"])


def test_export_is_private_and_needs_sign_in(client, anon):
    food = cat(client, "Food")
    spend(client, food, 99, "USD")
    client.post("/api/users", json={"username": "guest", "password": "guest passphrase 123"})
    guest = TestClient(main.app, base_url="https://testserver")
    guest.post("/api/auth/login", json={"username": "guest", "password": "guest passphrase 123"})
    assert len(rows_of(guest.get("/api/expenses/export.csv"))) == 1      # header only
    anon.cookies.clear()
    assert anon.get("/api/expenses/export.csv").status_code == 401
