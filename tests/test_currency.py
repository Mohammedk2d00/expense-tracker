# Two currencies, live rate, own rate, savings categories and goals. conftest fixes the "live" rate at 1,500 IQD per USD.
import time

import main
import rates


def cat(c, name, kind="spending"):
    return c.post("/api/categories", json={"name": name, "kind": kind}).json()["id"]


def spend(c, cid, price, currency, day="2026-11-10"):
    r = c.post("/api/expenses", json={"title": "x", "price": price, "category_id": cid, "spent_on": day, "currency": currency})
    assert r.status_code == 201, r.text
    return r.json()


def earn(c, amount, currency, day="2026-11-01"):
    assert c.post("/api/incomes", json={"title": "pay", "amount": amount, "received_on": day, "currency": currency}).status_code == 201


def set_currency(c, main, override=None):
    r = c.put("/api/currency", json={"main_currency": main, "rate_override": override})
    assert r.status_code == 200, r.text
    return r.json()


def report(c):
    return c.get("/api/reports/monthly?month=2026-11").json()


def test_mixed_currencies_convert_to_the_main_one(client):
    food = cat(client, "Food")
    earn(client, 1_500_000, "IQD")        # = $1,000 at 1,500
    spend(client, food, 150_000, "IQD")   # = $100
    spend(client, food, 50, "USD")
    r = report(client)
    assert (r["currency"], r["income"], r["total"], r["left"]) == ("USD", 1000, 150, 850)
    set_currency(client, "IQD")
    r = report(client)
    assert (r["currency"], r["income"], r["total"], r["left"]) == ("IQD", 1_500_000, 225_000, 1_275_000)


def test_entries_keep_the_rate_of_their_day(client):
    food = cat(client, "Food")
    first = spend(client, food, 150_000, "IQD")
    assert first["iqd_per_usd"] == 1500
    set_currency(client, "USD", override=1000)          # rate changes afterwards (own rate)
    second = spend(client, food, 150_000, "IQD")
    assert second["iqd_per_usd"] == 1000
    assert report(client)["total"] == 100 + 150          # each converted with its own rate


def test_own_rate_and_back_to_live(client):
    s = set_currency(client, "IQD", override=1450)
    assert (s["iqd_per_usd"], s["live"]["rate"], s["rate_override"]) == (1450, 1500, 1450)
    s = set_currency(client, "IQD", override=None)
    assert (s["iqd_per_usd"], s["rate_override"]) == (1500, None)
    assert client.get("/api/auth/me").json()["main_currency"] == "IQD"
    assert client.put("/api/currency", json={"main_currency": "EUR"}).status_code == 422
    assert client.put("/api/currency", json={"main_currency": "USD", "rate_override": 3}).status_code == 422  # not a sane rate


def test_new_entries_default_to_main_currency(client):
    set_currency(client, "IQD")
    food = cat(client, "Food")
    r = client.post("/api/expenses", json={"title": "x", "price": 5000, "category_id": food, "spent_on": "2026-11-10"})
    assert r.json()["currency"] == "IQD"
    assert client.post("/api/expenses", json={"title": "x", "price": 5, "category_id": food, "spent_on": "2026-11-10",
                                              "currency": "EUR"}).status_code == 422


def test_budget_in_another_currency_is_converted(client):
    food = cat(client, "Food")
    client.put(f"/api/budgets/{food}", json={"monthly_limit": 300_000, "currency": "IQD"})   # = $200
    spend(client, food, 250, "USD")
    row = report(client)["categories"][0]
    assert (row["total"], row["monthly_limit"]) == (250, 200)                                # over budget


def test_savings_count_as_put_aside_not_spent(client):
    food, car = cat(client, "Food"), cat(client, "Car fund", "savings")
    earn(client, 1000, "USD")
    spend(client, food, 300, "USD")
    spend(client, car, 300_000, "IQD")                                                       # = $200 put aside
    spend(client, food, 999, "USD", day="2026-10-05")
    spend(client, car, 9_999_000, "IQD", day="2026-10-06")                                   # savings never count as last month's spending
    r = report(client)
    assert (r["total"], r["put_aside"], r["left"], r["prev_total"]) == (300, 200, 500, 999)


def test_goal_progress_converts_to_the_goal_currency(client):
    car = cat(client, "Car fund", "savings")
    spend(client, car, 1_500_000, "IQD", day="2026-09-01")                                   # $1,000
    spend(client, car, 500, "USD", day="2026-11-01")
    goal = client.post("/api/goals", json={"name": "Car", "target": 5000, "currency": "USD", "category_id": car})
    assert goal.status_code == 201
    assert (goal.json()["saved"], goal.json()["category"]) == (1500, "Car fund")
    g = client.put(f"/api/goals/{goal.json()['id']}", json={"name": "Car", "target": 9_000_000, "currency": "IQD",
                                                            "category_id": car}).json()
    assert g["saved"] == 2_250_000
    assert len(client.get("/api/goals").json()) == 1


def test_goal_rules(client):
    food, car = cat(client, "Food"), cat(client, "Car fund", "savings")
    body = {"name": "Car", "target": 5000, "currency": "USD", "category_id": food}
    assert client.post("/api/goals", json=body).status_code == 422                          # not a savings category
    assert client.post("/api/goals", json={**body, "category_id": 999}).status_code == 404
    assert client.post("/api/goals", json={**body, "category_id": car}).status_code == 201
    assert client.post("/api/goals", json={**body, "category_id": car}).status_code == 409  # one goal per category
    assert client.post("/api/goals", json={**body, "category_id": car, "target": 0}).status_code == 422
    gid = client.get("/api/goals").json()[0]["id"]
    assert client.delete(f"/api/goals/{gid}").status_code == 204
    assert "Car fund" in [c["name"] for c in client.get("/api/categories").json()]          # category kept


def test_goals_are_private(client):
    car = cat(client, "Car fund", "savings")
    gid = client.post("/api/goals", json={"name": "Car", "target": 1, "currency": "USD", "category_id": car}).json()["id"]
    client.post("/api/users", json={"username": "guest", "password": "guest passphrase 123"})
    from fastapi.testclient import TestClient
    guest = TestClient(main.app, base_url="https://testserver")
    guest.post("/api/auth/login", json={"username": "guest", "password": "guest passphrase 123"})
    assert guest.get("/api/goals").json() == []
    assert guest.put(f"/api/goals/{gid}", json={"name": "x", "target": 1, "currency": "USD", "category_id": car}).status_code == 404
    assert guest.delete(f"/api/goals/{gid}").status_code == 404


# --- the live rate itself ---

def test_live_rate_is_cached_for_an_hour(anon, monkeypatch):
    calls = []
    monkeypatch.setattr(rates, "fetch_live", lambda: calls.append(1) or (1400.0, "src", "2026-11-28"))
    with main.get_conn() as conn:
        assert rates.live_rate(conn)["rate"] == 1400
        assert rates.live_rate(conn)["rate"] == 1400
        assert len(calls) == 1                                   # second call used the saved rate
        conn.execute("UPDATE exchange_rate SET fetched_at = ?", (int(time.time()) - rates.REFRESH_SECONDS,))
        monkeypatch.setattr(rates, "fetch_live", lambda: None)   # sources down: keep the last good rate
        assert rates.live_rate(conn) == {"rate": 1400, "source": "src", "as_of": "2026-11-28"}


def test_fallback_when_no_source_ever_answered(anon, monkeypatch):
    monkeypatch.setattr(rates, "fetch_live", lambda: None)
    with main.get_conn() as conn:
        assert rates.live_rate(conn)["rate"] == rates.FALLBACK_RATE


def test_fetch_ignores_broken_answers(monkeypatch):
    class Fake:
        def __init__(self, data): self.data = data
        def raise_for_status(self): pass
        def json(self): return self.data
    answers = iter([Fake({"rate": 0.0007, "date": "x"}),                                     # nonsense from source 1
                    Fake({"rates": {"IQD": 1513.9}, "time_last_update_utc": "Sun, 29 Nov 2026 00:02:31 +0000"})])
    monkeypatch.setattr(rates.httpx, "get", lambda url, timeout: next(answers))
    assert rates.fetch_live() == (1513.9, "ExchangeRate-API", "2026-11-29")
