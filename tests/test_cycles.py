"""The month starts on payday: an income marked as salary starts a new cycle (app/cycles.py)."""

from datetime import date

from app.routers import budgets, reports

from test_currency import cat, spend


def salary(c, day, amount=1000, is_salary=True):
    r = c.post("/api/incomes", json={"title": "Salary", "amount": amount, "received_on": day, "currency": "USD",
                                     "salary": is_salary})
    assert r.status_code == 201, r.text
    return r.json()


def report(c, month=None):
    return c.get("/api/reports/monthly" + (f"?month={month}" if month else "")).json()


def span(r):
    return r["start"], r["end"]


def today_is(monkeypatch, day):
    for module in (reports, budgets):
        monkeypatch.setattr(module, "today", lambda: date.fromisoformat(day))


def test_month_runs_from_payday_to_payday(client, monkeypatch):
    food = cat(client, "Food")
    assert salary(client, "2026-12-16")["salary"] is True
    spend(client, food, 10, "USD", day="2026-12-10")                             # before payday: November's cycle
    spend(client, food, 20, "USD", day="2026-12-20")
    assert span(report(client, "2026-11")) == ("2026-11-01", "2026-12-15")        # before the first salary: from the 1st
    assert span(report(client, "2026-12")) == ("2026-12-16", "2027-01-15")        # January's payday expected on the 16th
    assert (report(client, "2026-11")["total"], report(client, "2026-12")["total"]) == (10, 20)
    assert report(client, "2026-12")["income"] == 1000

    today_is(monkeypatch, "2027-01-10")                                          # salary not in yet: still December's
    assert report(client)["month"] == "2026-12"
    today_is(monkeypatch, "2027-01-20")                                          # past the expected payday
    assert report(client)["month"] == "2027-01"

    salary(client, "2027-01-13")                                                 # January's salary came early
    assert span(report(client, "2026-12")) == ("2026-12-16", "2027-01-12")
    assert span(report(client, "2027-01")) == ("2027-01-13", "2027-02-12")


def test_only_salary_starts_a_cycle(client):
    salary(client, "2026-12-16", is_salary=False)                                # a gift doesn't move the month
    assert span(report(client, "2026-12")) == ("2026-12-01", "2026-12-31")
    salary(client, "2026-12-20")
    salary(client, "2026-12-25")                                                 # two in one month: the first counts
    assert report(client, "2026-12")["start"] == "2026-12-20"


def test_carried_trend_and_rollover_follow_cycles(client, monkeypatch):
    food = cat(client, "Food")
    salary(client, "2026-11-15")
    spend(client, food, 100, "USD", day="2026-11-10")                             # October's cycle (Oct 1 - Nov 14)
    spend(client, food, 30, "USD", day="2026-12-10")                              # November's cycle
    assert report(client, "2026-11")["carried"] == -100                          # everything before Nov 15
    points = {p["month"]: p for p in client.get("/api/reports/trend?month=2026-12&months=3").json()["points"]}
    assert (points["2026-10"]["spent"], points["2026-11"]["spent"], points["2026-11"]["income"]) == (100, 30, 1000)

    today_is(monkeypatch, "2026-11-20")
    client.put(f"/api/budgets/{food}", json={"monthly_limit": 50, "currency": "USD", "rollover": True})
    r = next(c for c in report(client, "2026-12")["categories"] if c["category_id"] == food)
    assert r["rolled_over"] == 20                                                # 50 - 30 spent in November's cycle


def test_repeating_salary_marks_what_it_adds(client):
    item = client.post("/api/recurring", json={"kind": "income", "title": "Salary", "amount": 1000, "currency": "USD",
                                               "day": 15, "next_month": "2026-12", "salary": True}).json()
    assert item["salary"] is True
    client.post(f"/api/recurring/{item['id']}/add", json={"month": "2026-12", "date": "2026-12-14"})
    assert client.get("/api/incomes").json()[0]["salary"] is True
    assert report(client, "2026-12")["start"] == "2026-12-14"
