# "Load more" lists, their summary totals, and the one-request trend for the dashboard chart.
from test_currency import cat, earn, report, set_currency, spend


def test_limit_returns_the_newest(client):
    food = cat(client, "Food")
    for day in range(1, 11):
        spend(client, food, day, "USD", day=f"2026-11-{day:02d}")
    titles = client.get("/api/expenses?limit=3").json()
    assert [e["spent_on"] for e in titles] == ["2026-11-10", "2026-11-09", "2026-11-08"]
    assert len(client.get("/api/expenses").json()) == 10                     # no limit: everything, as before
    assert client.get("/api/expenses?limit=0").status_code == 422
    assert client.get("/api/expenses?limit=5000").status_code == 422
    earn(client, 1, "USD", day="2026-11-01"); earn(client, 2, "USD", day="2026-11-02")
    assert [i["amount"] for i in client.get("/api/incomes?limit=1").json()] == [2]


def test_summary_covers_everything_matching_the_filters(client):
    food, fun = cat(client, "Food"), cat(client, "Fun")
    spend(client, food, 10, "USD")
    spend(client, food, 15_000, "IQD")                                       # $10 at 1,500
    spend(client, fun, 7, "USD")
    assert client.get("/api/expenses/summary").json() == {"count": 3, "total": 27, "currency": "USD"}
    assert client.get(f"/api/expenses/summary?category={food}").json() == {"count": 2, "total": 20, "currency": "USD"}
    set_currency(client, "IQD")
    assert client.get(f"/api/expenses/summary?category={food}").json()["total"] == 30_000
    earn(client, 1_500_000, "IQD")
    assert client.get("/api/incomes/summary").json() == {"count": 1, "total": 1_500_000, "currency": "IQD"}


def test_summary_is_private(client):
    food = cat(client, "Food")
    spend(client, food, 99, "USD")
    client.post("/api/users", json={"username": "guest", "password": "guest passphrase 123"})
    from fastapi.testclient import TestClient
    import main
    guest = TestClient(main.app, base_url="https://testserver")
    guest.post("/api/auth/login", json={"username": "guest", "password": "guest passphrase 123"})
    assert guest.get("/api/expenses/summary").json()["count"] == 0
    assert guest.get("/api/incomes/summary").json()["count"] == 0


def test_trend_matches_the_monthly_reports(client):
    food, car = cat(client, "Food"), cat(client, "Car fund", "savings")
    for m, usd, iqd in [("2026-08", 40, 30_000), ("2026-10", 5, 0), ("2026-11", 12.5, 15_000)]:
        spend(client, food, usd, "USD", day=f"{m}-03")
        if iqd:
            spend(client, food, iqd, "IQD", day=f"{m}-04")
        earn(client, 1000, "USD", day=f"{m}-01")
    spend(client, car, 500, "USD", day="2026-11-05")                         # savings: not spending
    t = client.get("/api/reports/trend?month=2026-11").json()
    assert t["currency"] == "USD"
    assert [p["month"] for p in t["points"]] == ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11"]
    assert [p["spent"] for p in t["points"]] == [0, 0, 60, 0, 5, 22.5]
    assert [p["income"] for p in t["points"]] == [0, 0, 1000, 0, 1000, 1000]
    nov = report(client)                                                     # same numbers as the full report
    assert (t["points"][-1]["spent"], t["points"][-1]["income"]) == (nov["total"], nov["income"])
    assert len(client.get("/api/reports/trend?month=2026-11&months=12").json()["points"]) == 12
    assert client.get("/api/reports/trend?months=99").status_code == 422
