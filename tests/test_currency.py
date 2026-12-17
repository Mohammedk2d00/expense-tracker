# Two currencies, live rate, own rate, savings categories and goals. conftest fixes the "live" rate at 1,500 IQD per USD.
import sqlite3
import time

import main
from app import config, security, web
from app import db as database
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
    assert (r["total"], r["put_aside"], r["prev_total"]) == (300, 200, 999)
    assert (r["carried"], r["left"]) == (-999 - 6666, 500 - 999 - 6666)                    # October's money carries over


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
    with database.get_conn() as conn:
        assert rates.live_rate(conn)["rate"] == 1400
        assert rates.live_rate(conn)["rate"] == 1400
        assert len(calls) == 1                                   # second call used the saved rate
        conn.execute("UPDATE exchange_rate SET fetched_at = ?", (int(time.time()) - rates.REFRESH_SECONDS,))
        conn.commit()
        monkeypatch.setattr(rates, "fetch_live", lambda: None)   # sources down: keep the last good rate
        assert rates.live_rate(conn) == {"rate": 1400, "source": "src", "as_of": "2026-11-28"}
        rates._refresher.join()


def test_fallback_when_no_source_ever_answered(anon, monkeypatch):
    calls = []
    monkeypatch.setattr(rates, "fetch_live", lambda: calls.append(1) or None)
    with database.get_conn() as conn:
        assert rates.live_rate(conn)["rate"] == rates.FALLBACK_RATE
        assert rates.live_rate(conn)["rate"] == rates.FALLBACK_RATE
        assert len(calls) == 1                                   # the next request doesn't wait for the sources again
        conn.execute("UPDATE exchange_rate SET fetched_at = ?", (int(time.time()) - rates.REFRESH_SECONDS,))
        conn.commit()
        monkeypatch.setattr(rates, "fetch_live", lambda: (1400.0, "src", "2026-11-28"))
        rates.live_rate(conn)                                    # 5 minutes later: retried in the background
        rates._refresher.join()
        assert rates.live_rate(conn)["rate"] == 1400


def test_fetch_ignores_broken_answers(monkeypatch):
    class Fake:
        def __init__(self, data): self.data = data
        def raise_for_status(self): pass
        def json(self): return self.data
    answers = iter([Fake({"rate": 0.0007, "date": "x"}),                                     # nonsense from source 1
                    Fake({"rates": {"IQD": 1513.9}, "time_last_update_utc": "Sun, 29 Nov 2026 00:02:31 +0000"})])
    monkeypatch.setattr(rates.httpx, "get", lambda url, timeout: next(answers))
    assert rates.fetch_live() == (1513.9, "ExchangeRate-API", "2026-11-29")


# --- money is stored in whole minor units (cents / dinars) ---

def test_sums_are_exact(client):
    food = cat(client, "Food")
    for price in ["0.1", "0.2"]:                       # the classic float trap: 0.1 + 0.2 = 0.30000000000000004
        client.post("/api/expenses", content=f'{{"title": "x", "price": {price}, "category_id": {food}, '
                                             f'"spent_on": "2026-11-10", "currency": "USD"}}',
                    headers={"Content-Type": "application/json"})
    assert report(client)["total"] == 0.3
    db = sqlite3.connect(database.DB_PATH)
    assert db.execute("SELECT price_minor FROM expenses ORDER BY id").fetchall() == [(10,), (20,)]  # cents


def test_too_many_decimals_refused(client):
    food, car = cat(client, "Food"), cat(client, "Car fund", "savings")
    bad = [("/api/expenses", {"title": "x", "price": 12.345, "category_id": food, "spent_on": "2026-11-10", "currency": "USD"}),
           ("/api/expenses", {"title": "x", "price": 1500.5, "category_id": food, "spent_on": "2026-11-10", "currency": "IQD"}),
           ("/api/incomes", {"title": "x", "amount": 1.001, "received_on": "2026-11-10", "currency": "USD"}),
           ("/api/goals", {"name": "Car", "target": 10.5, "currency": "IQD", "category_id": car})]
    for path, body in bad:
        r = client.post(path, json=body)
        assert r.status_code == 422 and "decimal places" in r.json()["detail"], (path, r.text)
    assert client.put(f"/api/budgets/{food}", json={"monthly_limit": 99.999, "currency": "USD"}).status_code == 422
    assert client.post("/api/expenses", json={**bad[0][1], "price": 12.34}).status_code == 201   # 2 decimals is fine


def test_old_float_amounts_migrate_to_whole_units(tmp_path, monkeypatch):
    # a database from before this change (44 migrations), money stored as REAL
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "v44.db"))
    all_migrations = database.MIGRATIONS
    monkeypatch.setattr(database, "MIGRATIONS", all_migrations[:44])
    database.run_migrations()
    db = sqlite3.connect(database.DB_PATH)
    db.execute("INSERT INTO users (username, password_hash, totp_secret, created_at) VALUES ('me', 'x', 'S', 0)")
    db.execute("INSERT INTO categories (name, user_id, kind) VALUES ('Car', 1, 'savings')")
    db.executemany("INSERT INTO expenses (title, price, category_id, spent_on, user_id, currency) VALUES (?, ?, 1, '2026-11-01', 1, ?)",
                   [("a", 12.5, "USD"), ("b", 0.1, "USD"), ("c", 25000, "IQD")])
    db.execute("INSERT INTO incomes (title, amount, received_on, user_id, currency) VALUES ('pay', 1750000, '2026-11-01', 1, 'IQD')")
    db.execute("INSERT INTO budgets (category_id, monthly_limit, currency) VALUES (1, 99.99, 'USD')")
    db.execute("INSERT INTO goals (user_id, category_id, name, target, currency, created_at) VALUES (1, 1, 'Car', 5000, 'USD', 0)")
    db.commit()
    db.close()

    monkeypatch.setattr(database, "MIGRATIONS", all_migrations)
    database.run_migrations()
    db = sqlite3.connect(database.DB_PATH)
    assert db.execute("SELECT price_minor FROM expenses ORDER BY id").fetchall() == [(1250,), (10,), (25000,)]
    assert db.execute("SELECT amount_minor FROM incomes").fetchone() == (1750000,)
    assert db.execute("SELECT limit_minor FROM budgets").fetchone() == (9999,)
    assert db.execute("SELECT target_minor FROM goals").fetchone() == (500000,)
    columns = {r[1] for r in db.execute("PRAGMA table_info(expenses)")}
    assert "price" not in columns and "price_minor" in columns          # the float column is gone



def test_stale_rate_is_refreshed_without_making_the_request_wait(anon, monkeypatch):
    monkeypatch.setattr(rates, "fetch_live", lambda: (1400.0, "old", "2026-11-27"))
    with database.get_conn() as conn:
        rates.live_rate(conn)                                     # first time: waits, saves 1,400
        conn.execute("UPDATE exchange_rate SET fetched_at = ?", (int(time.time()) - rates.REFRESH_SECONDS,))
        conn.commit()

        def slow():
            time.sleep(0.5)
            return (1510.0, "new", "2026-11-29")
        monkeypatch.setattr(rates, "fetch_live", slow)
        started = time.monotonic()
        assert rates.live_rate(conn)["rate"] == 1400              # the saved rate, immediately
        assert time.monotonic() - started < 0.3
        rates._refresher.join()                                   # the background refresh finishes
        assert rates.live_rate(conn) == {"rate": 1510.0, "source": "new", "as_of": "2026-11-29"}


# --- paid from savings: the money left Left once, when it was put aside ---

def pay_from(c, cid, savings, price, day="2026-11-20"):
    return c.post("/api/expenses", json={"title": "part", "price": price, "category_id": cid, "spent_on": day,
                                         "currency": "USD", "paid_from": savings})


def test_paid_from_savings_counts_once(client):
    parts, fund = cat(client, "Wayfinder spending"), cat(client, "Wayfinder", "savings")
    client.post("/api/goals", json={"name": "Wayfinder", "target": 5000, "currency": "USD", "category_id": fund})
    earn(client, 1000, "USD")
    spend(client, fund, 400, "USD")                                  # put $400 aside
    r = report(client)
    assert (r["put_aside"], r["left"]) == (400, 600)
    assert pay_from(client, parts, fund, 300).status_code == 201     # then spend $300 of it
    r = report(client)
    assert (r["total"], r["put_aside"], r["left"]) == (300, 100, 600)  # spending up, savings down, Left unchanged
    assert {c["name"]: c["total"] for c in r["categories"]} == {"Wayfinder spending": 300, "Wayfinder": 100}
    assert client.get("/api/goals").json()[0]["saved"] == 400        # the goal keeps everything ever put in
    # next month starts from the same Left: the $300 isn't taken twice
    assert client.get("/api/reports/monthly?month=2026-12").json()["carried"] == 600


def test_paid_from_must_be_own_savings(client):
    food, other_food, fund = cat(client, "Food"), cat(client, "Snacks"), cat(client, "Fund", "savings")
    assert pay_from(client, food, other_food, 5).status_code == 422  # not a savings category
    assert pay_from(client, fund, fund, 5).status_code == 422        # savings can't be paid from savings
    assert pay_from(client, food, 999, 5).status_code == 404         # not one of this person's categories
    e = pay_from(client, food, fund, 5).json()
    assert (e["paid_from"], e["paid_from_name"]) == (fund, "Fund")
    edited = client.put(f"/api/expenses/{e['id']}", json={"title": "part", "price": 5, "category_id": food,
                                                           "spent_on": "2026-11-20", "paid_from": None}).json()
    assert edited["paid_from"] is None                               # editing can turn it off again
