# Spending alerts: over budget, spending too fast for this point in the month, or well above the usual monthly amount.
# reports.today is pinned per test; conftest fixes the rate at 1,500 IQD per USD.
from datetime import date

from app.routers import reports
from test_users import add_guest, sign_in_guest


def category(c, name, kind="spending", limit=None, currency="USD"):
    cid = c.post("/api/categories", json={"name": name, "kind": kind}).json()["id"]
    if limit:
        assert c.put(f"/api/budgets/{cid}", json={"monthly_limit": limit, "currency": currency}).status_code == 200
    return cid


def spend(c, cid, price, day, currency="USD"):
    r = c.post("/api/expenses", json={"title": "x", "price": price, "category_id": cid, "spent_on": day, "currency": currency})
    assert r.status_code == 201, r.text


def alerts(c, month="2026-11"):
    r = c.get(f"/api/reports/alerts?month={month}")
    assert r.status_code == 200, r.text
    return r.json()["alerts"]


def on(monkeypatch, day):
    monkeypatch.setattr(reports, "today", lambda: date.fromisoformat(day))


def test_nothing_to_say(client, monkeypatch):
    on(monkeypatch, "2026-11-20")
    food = category(client, "Food", limit=300)
    spend(client, food, 100, "2026-11-05")
    assert alerts(client) == []


def test_over_budget(client, monkeypatch):
    on(monkeypatch, "2026-12-15")
    food = category(client, "Food", limit=300)
    spend(client, food, 320, "2026-11-05")
    assert alerts(client) == [{"category_id": food, "name": "Food", "kind": "over", "total": 320, "limit": 300,
                               "projected": None, "usual": None}]


def test_spending_too_fast(client, monkeypatch):
    food = category(client, "Food", limit=300)
    spend(client, food, 150, "2026-11-02")
    on(monkeypatch, "2026-11-10")                       # a third of the month gone, half the budget spent
    [alert] = alerts(client)
    assert (alert["kind"], alert["projected"]) == ("pace", 450)
    on(monkeypatch, "2026-11-03")                       # too early in the month to tell
    assert alerts(client) == []
    on(monkeypatch, "2026-12-10")                       # a finished month has no pace, only "over"
    assert alerts(client) == []


def test_unusual_amount(client, monkeypatch):
    on(monkeypatch, "2026-11-12")
    taxi = category(client, "Taxi")                     # no budget needed
    for day in ("2026-08-03", "2026-09-03", "2026-10-03"):
        spend(client, taxi, 40, day)
    spend(client, taxi, 90, "2026-11-04")
    [alert] = alerts(client)
    assert (alert["kind"], alert["total"], alert["usual"]) == ("unusual", 90, 40)


def test_unusual_needs_history_and_a_real_difference(client, monkeypatch):
    on(monkeypatch, "2026-11-12")
    new, small = category(client, "New"), category(client, "Small")
    spend(client, new, 40, "2026-10-03")                # only one earlier month: no "usual" yet
    spend(client, new, 200, "2026-11-04")
    for day in ("2026-09-03", "2026-10-03"):
        spend(client, small, 5, day)
    spend(client, small, 15, "2026-11-04")              # 3x usual, but only $10 more
    assert alerts(client) == []


def test_most_serious_alert_only_and_savings_ignored(client, monkeypatch):
    on(monkeypatch, "2026-11-20")
    food = category(client, "Food", limit=100)
    car = category(client, "Car fund", kind="savings", limit=100)
    for day in ("2026-09-03", "2026-10-03"):
        spend(client, food, 40, day)
    spend(client, food, 150, "2026-11-04")              # over budget AND unusual: shown once, as "over"
    spend(client, car, 500, "2026-11-04")               # putting money aside is never a warning
    assert [(a["name"], a["kind"]) for a in alerts(client)] == [("Food", "over")]


def test_main_currency(client, monkeypatch):
    on(monkeypatch, "2026-11-20")
    rent = category(client, "Rent", limit=300000, currency="IQD")
    spend(client, rent, 250, "2026-11-01")              # 375,000 IQD
    client.put("/api/currency", json={"main_currency": "IQD", "rate_override": None})
    [alert] = alerts(client)
    assert (alert["kind"], alert["total"], alert["limit"]) == ("over", 375000, 300000)


def test_private_per_person(client, monkeypatch):
    on(monkeypatch, "2026-12-15")
    food = category(client, "Food", limit=10)
    spend(client, food, 50, "2026-11-05")
    add_guest(client)
    assert alerts(sign_in_guest()) == []
