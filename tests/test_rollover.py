"""Budget rollover: unspent budget carries into next month (opt-in per budget); overspending carries nothing."""

from datetime import date

from app.routers import budgets

from test_currency import cat, spend


def on(monkeypatch, day):
    monkeypatch.setattr(budgets, "today", lambda: date.fromisoformat(day))


def budget(c, cid, month):
    rows = c.get(f"/api/reports/monthly?month={month}").json()["categories"]
    row = next(r for r in rows if r["category_id"] == cid)
    return row["monthly_limit"], row["rolled_over"]


def set_budget(c, cid, **body):
    r = c.put(f"/api/budgets/{cid}", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_leftovers_roll_over_month_to_month(client, monkeypatch):
    gaming, gym = cat(client, "Gaming"), cat(client, "Gym")
    on(monkeypatch, "2026-10-15")
    assert set_budget(client, gaming, monthly_limit=100, currency="USD", rollover=True)["rollover"] is True
    set_budget(client, gym, monthly_limit=20, currency="USD")                 # no rollover
    spend(client, gaming, 30, "USD", day="2026-10-05")
    assert budget(client, gaming, "2026-10") == (100, 0)                      # counting starts this month
    assert budget(client, gaming, "2026-11") == (170, 70)                     # 70 unspent in October
    assert budget(client, gym, "2026-11") == (20, 0)                          # Gym budget doesn't roll over
    spend(client, gaming, 200, "USD", day="2026-11-05")                       # 30 over the 170
    assert budget(client, gaming, "2026-12") == (100, 0)                      # overspending carries nothing
    assert budget(client, gaming, "2027-01") == (200, 100)                    # nothing spent in December

    on(monkeypatch, "2027-01-10")
    set_budget(client, gaming, monthly_limit=50, currency="USD")              # rollover left out: stays on
    assert budget(client, gaming, "2027-01") == (150, 100)                    # what had rolled in is kept
    assert budget(client, gaming, "2027-02") == (200, 150)                    # the new limit counts from January
    set_budget(client, gaming, monthly_limit=50, currency="USD", rollover=False)
    assert budget(client, gaming, "2027-02") == (50, 0)
    assert set_budget(client, gaming, monthly_limit=50, currency="USD")["rollover"] is False


def test_rollover_in_another_currency(client, monkeypatch):
    food = cat(client, "Food")
    on(monkeypatch, "2026-10-01")
    set_budget(client, food, monthly_limit=15000, currency="IQD", rollover=True)   # = $10
    assert budget(client, food, "2026-11") == (20, 10)                              # shown in USD
