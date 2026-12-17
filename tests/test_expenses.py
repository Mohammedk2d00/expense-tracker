# Every test: 1) do something with the client, 2) assert what should be true.
# Each test starts with an empty database (see conftest.py), so the first row of each table always gets id 1.

import sqlite3

import main
from app import config, security, web
from app import db as database

VALID = {"title": "Pizza", "price": 12.5, "category_id": 1, "spent_on": "2026-11-20"}


def add_category(client, name="food"):
    return client.post("/api/categories", json={"name": name})


def add(client, **changes):
    """Create an expense with valid data, overriding any fields passed in.
    Creates category 1 ("food") first; when it already exists that call just gets a 409."""
    add_category(client)
    return client.post("/api/expenses", json={**VALID, **changes})


def titles(client, query=""):
    return [e["title"] for e in client.get(f"/api/expenses{query}").json()]


# --- expenses: create, read, update, delete ---

def test_create_and_get(client):
    response = add(client)
    assert response.status_code == 201
    expected = {"id": 1, "title": "Pizza", "price": 12.5, "category_id": 1, "category": "food", "spent_on": "2026-11-20",
                "currency": "USD", "iqd_per_usd": 1500.0, "paid_from": None, "paid_from_name": None}
    assert response.json() == expected
    assert client.get("/api/expenses/1").json() == expected


def test_list_newest_first(client):
    add(client)
    add(client, title="Salad", spent_on="2026-10-01")
    assert titles(client) == ["Pizza", "Salad"]


def test_update(client):
    add(client)
    response = client.put("/api/expenses/1", json={**VALID, "title": "Burger"})
    assert response.status_code == 200 and response.json()["title"] == "Burger"
    assert titles(client) == ["Burger"]


def test_delete(client):
    add(client)
    assert client.delete("/api/expenses/1").status_code == 204
    assert titles(client) == []


# --- 404: the id does not exist ---

def test_missing_expense(client):
    add_category(client)
    assert client.get("/api/expenses/999").status_code == 404
    assert client.put("/api/expenses/999", json=VALID).status_code == 404
    assert client.delete("/api/expenses/999").status_code == 404


# --- 422: bad input is rejected and nothing is saved ---

def test_rejects_bad_input(client):
    bad_inputs = [
        {"price": -5},
        {"price": 0},
        {"price": "abc"},
        {"price": "inf"},
        {"title": "   "},
        {"category_id": None},
        {"category_id": "abc"},
        {"spent_on": "2026-02-30"},
        {"spent_on": "yesterday"},
    ]
    for change in bad_inputs:
        assert add(client, **change).status_code == 422, change
    assert titles(client) == []  # none of them got saved


def test_update_rejects_bad_input(client):
    add(client)
    assert client.put("/api/expenses/1", json={**VALID, "price": -1}).status_code == 422


# --- categories ---

def test_categories(client):
    assert add_category(client, "Food").json() == {"id": 1, "name": "Food", "kind": "spending"}
    add_category(client, "  transport ")  # spaces trimmed
    assert client.get("/api/categories").json() == [{"id": 1, "name": "Food", "kind": "spending"},
                                                    {"id": 2, "name": "transport", "kind": "spending"}]


def test_duplicate_category_rejected(client):
    add_category(client, "Food")
    assert add_category(client, "food").status_code == 409  # NOCASE
    assert add_category(client, "   ").status_code == 422


def test_unknown_category_rejected(client):
    assert add(client, category_id=99).status_code == 404
    assert titles(client) == []


def test_cannot_delete_category_in_use(client):
    add(client)
    assert client.delete("/api/categories/1").status_code == 409
    client.delete("/api/expenses/1")
    assert client.delete("/api/categories/1").status_code == 204


def test_delete_missing_category(client):
    assert client.delete("/api/categories/999").status_code == 404


def test_migration_keeps_old_categories(tmp_path, monkeypatch):
    # build a database as it was before F2 (migrations 1-2), with free-text categories
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "old.db"))
    all_migrations = database.MIGRATIONS
    monkeypatch.setattr(database, "MIGRATIONS", all_migrations[:2])
    database.run_migrations()
    conn = sqlite3.connect(database.DB_PATH)
    conn.executemany("INSERT INTO expenses (title, price, category, spent_on) VALUES (?, ?, ?, ?)", [
        ("Pizza", 12.5, "food", "2026-11-01"),
        ("Bus", 2.0, "Transport ", "2026-11-02"),
        ("Burger", 8.0, "Food", "2026-11-03"),
    ])
    conn.commit()
    conn.close()

    monkeypatch.setattr(database, "MIGRATIONS", all_migrations)
    database.run_migrations()

    conn = database.get_conn()
    rows = conn.execute("""SELECT e.id, e.title, c.name FROM expenses e
                           JOIN categories c ON c.id = e.category_id ORDER BY e.id""").fetchall()
    names = [r[0] for r in conn.execute("SELECT name FROM categories ORDER BY name")]
    conn.close()
    assert [tuple(r) for r in rows] == [(1, "Pizza", "food"), (2, "Bus", "Transport"), (3, "Burger", "food")]
    assert names == ["food", "Transport"]


# --- filter and search ---

def seed(client):
    """food = category 1, transport = category 2; four expenses across October and November."""
    add_category(client, "food")
    add_category(client, "transport")
    for title, price, cat, day in [("Pizza", 10, 1, "2026-11-05"), ("Pizza night", 20, 1, "2026-10-20"),
                                   ("Salad", 5, 1, "2026-11-10"), ("Bus", 2, 2, "2026-11-07")]:
        client.post("/api/expenses", json={"title": title, "price": price, "category_id": cat, "spent_on": day})


def test_filter_by_category(client):
    seed(client)
    assert titles(client, "?category=2") == ["Bus"]


def test_filter_by_date_range(client):
    seed(client)
    assert titles(client, "?from=2026-11-06") == ["Salad", "Bus"]
    assert titles(client, "?to=2026-11-05") == ["Pizza", "Pizza night"]


def test_search_title(client):
    seed(client)
    assert titles(client, "?q=PIZZA") == ["Pizza", "Pizza night"]


def test_filters_combine(client):
    seed(client)
    assert titles(client, "?category=1&from=2026-11-01&to=2026-11-30&q=pizza") == ["Pizza"]


def test_empty_filters_show_everything(client):
    seed(client)  # what a blank filter form sends
    assert titles(client, "?category=&from=&to=&q=") == ["Salad", "Bus", "Pizza", "Pizza night"]


# --- monthly report ---

def report(client, month):
    return client.get(f"/api/reports/monthly?month={month}")


def test_monthly_report_totals(client):
    add_category(client, "food")
    add_category(client, "transport")
    for title, price, cat, day in [("Pizza", 10, 1, "2026-11-01"), ("Salad", 5.25, 1, "2026-11-30"),
                                   ("Bus", 2, 2, "2026-11-07"), ("Taxi", 1.5, 2, "2026-11-15"),
                                   ("October", 100, 1, "2026-10-31"), ("December", 100, 1, "2026-12-01")]:
        client.post("/api/expenses", json={"title": title, "price": price, "category_id": cat, "spent_on": day})
    # by hand: food 10 + 5.25 = 15.25, transport 2 + 1.5 = 3.50, total 18.75 (Oct 31 and Dec 1 left out)
    assert report(client, "2026-11").json() == {
        "month": "2026-11", "prev_month": "2026-10", "next_month": "2026-12", "currency": "USD", "iqd_per_usd": 1500.0,
        "start": "2026-11-01", "end": "2026-11-30", "total": 18.75, "prev_total": 100, "income": 0, "put_aside": 0, "carried": -100, "left": -118.75,
        "categories": [{"category_id": 1, "name": "food", "kind": "spending", "n": 2, "total": 15.25, "monthly_limit": None, "rolled_over": 0},
                       {"category_id": 2, "name": "transport", "kind": "spending", "n": 2, "total": 3.5, "monthly_limit": None, "rolled_over": 0}],
    }


def test_report_prev_next(client):
    r = report(client, "2026-01").json()
    assert (r["prev_month"], r["next_month"]) == ("2025-12", "2026-02")
    r = report(client, "2026-12").json()
    assert (r["prev_month"], r["next_month"]) == ("2026-11", "2027-01")


def test_report_defaults_to_this_month(client):
    from datetime import date
    r = client.get("/api/reports/monthly").json()
    assert r["month"] == f"{date.today():%Y-%m}" and r["categories"] == []


def test_report_rejects_bad_month(client):
    for bad in ["2026-13", "2026-1", "abc"]:
        assert report(client, bad).status_code == 422, bad


# --- budgets ---

def set_budget(client, category_id, limit):
    return client.put(f"/api/budgets/{category_id}", json={"monthly_limit": limit})


def test_report_shows_budgets(client):
    for name in ["food", "transport", "rent"]:
        add_category(client, name)
    set_budget(client, 1, 10)
    set_budget(client, 2, 50)
    set_budget(client, 3, 500)
    client.post("/api/expenses", json={"title": "Pizza", "price": 12, "category_id": 1, "spent_on": "2026-11-05"})
    client.post("/api/expenses", json={"title": "Bus", "price": 2, "category_id": 2, "spent_on": "2026-11-05"})
    rows = {c["name"]: c for c in report(client, "2026-11").json()["categories"]}
    assert rows["food"]["total"] > rows["food"]["monthly_limit"]              # 12 > 10: over budget
    assert rows["transport"]["total"] <= rows["transport"]["monthly_limit"]   # 2 <= 50
    assert rows["rent"] == {"category_id": 3, "name": "rent", "kind": "spending", "n": 0, "total": 0,
                            "monthly_limit": 500, "rolled_over": 0}  # shown with no spending


def test_budget_set_update_remove(client):
    add_category(client, "food")
    assert client.get("/api/budgets").json() == [{"category_id": 1, "name": "food", "monthly_limit": None, "currency": None, "rollover": False}]
    assert set_budget(client, 1, 10).json()["monthly_limit"] == 10
    assert set_budget(client, 1, 25).json()["monthly_limit"] == 25  # second save updates, not duplicates
    assert set_budget(client, 1, None).json()["monthly_limit"] is None  # null removes
    assert client.get("/api/budgets").json()[0]["monthly_limit"] is None


def test_budget_rejects_bad_input(client):
    add_category(client, "food")
    for bad in [0, -5, "abc", "inf"]:
        assert set_budget(client, 1, bad).status_code == 422, bad
    assert set_budget(client, 99, 10).status_code == 404  # unknown category


def test_delete_category_removes_its_budget(client):
    add_category(client, "food")
    set_budget(client, 1, 10)
    assert client.delete("/api/categories/1").status_code == 204


# --- docs ---

def test_docs_list_every_endpoint(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert {"/api/expenses", "/api/expenses/{expense_id}", "/api/reports/monthly",
            "/api/categories", "/api/categories/{category_id}", "/api/budgets",
            "/api/budgets/{category_id}", "/api/incomes", "/api/incomes/{income_id}"} <= set(paths)


# --- income ---

INCOME = {"title": "Salary", "amount": 2500, "received_on": "2026-11-01"}


def test_income_crud(client):
    response = client.post("/api/incomes", json=INCOME)
    assert response.status_code == 201
    assert response.json() == {"id": 1, "title": "Salary", "amount": 2500, "received_on": "2026-11-01",
                               "currency": "USD", "iqd_per_usd": 1500.0, "salary": False}
    assert client.put("/api/incomes/1", json={**INCOME, "amount": 2600}).json()["amount"] == 2600
    assert client.get("/api/incomes/1").json()["amount"] == 2600
    assert client.delete("/api/incomes/1").status_code == 204
    assert client.get("/api/incomes").json() == []


def test_income_missing_and_bad_input(client):
    assert client.get("/api/incomes/9").status_code == 404
    assert client.put("/api/incomes/9", json=INCOME).status_code == 404
    assert client.delete("/api/incomes/9").status_code == 404
    for bad in [{"amount": 0}, {"amount": -1}, {"amount": "inf"}, {"title": " "}, {"received_on": "2026-02-30"}]:
        assert client.post("/api/incomes", json={**INCOME, **bad}).status_code == 422, bad
    assert client.get("/api/incomes").json() == []


def test_income_filters(client):
    client.post("/api/incomes", json=INCOME)
    client.post("/api/incomes", json={"title": "Freelance logo", "amount": 300, "received_on": "2026-11-20"})
    client.post("/api/incomes", json={**INCOME, "received_on": "2026-10-01"})
    titles = lambda q: [i["title"] for i in client.get(f"/api/incomes{q}").json()]
    assert titles("") == ["Freelance logo", "Salary", "Salary"]  # newest first
    assert titles("?from=2026-11-01&to=2026-11-30") == ["Freelance logo", "Salary"]
    assert titles("?q=free") == ["Freelance logo"]


def test_report_income_and_saved(client):
    add(client, price=400, spent_on="2026-11-03")
    add(client, price=250, spent_on="2026-10-03")
    client.post("/api/incomes", json=INCOME)                                         # Nov 2500
    client.post("/api/incomes", json={**INCOME, "amount": 99, "received_on": "2026-12-01"})  # not in Nov
    r = report(client, "2026-11").json()
    assert (r["income"], r["total"], r["carried"], r["left"], r["prev_total"]) == (2500, 400, -250, 1850, 250)


def test_leftover_carries_into_later_months(client):
    client.post("/api/incomes", json={**INCOME, "amount": 1000, "received_on": "2026-10-01"})
    add(client, price=400, spent_on="2026-10-20")
    nov = report(client, "2026-11").json()
    assert (nov["carried"], nov["left"]) == (600, 600)            # nothing new in Nov: Oct's 600 is still there
    add(client, price=50, spent_on="2026-11-02")
    dec = report(client, "2026-12").json()
    assert (dec["carried"], dec["left"]) == (550, 550)            # Oct 600 + Nov -50
    assert report(client, "2026-10").json()["carried"] == 0       # nothing before October
