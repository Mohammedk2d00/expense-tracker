# Every test: 1) do something with the client, 2) assert what should be true.
# Each test starts with an empty database (see conftest.py), so the first expense always gets id 1.

import sqlite3

import main

VALID = {"title": "Pizza", "price": "12.50", "category_id": "1", "spent_on": "2026-11-20"}


def add(client, **changes):
    """Submit the add form with valid data, overriding any fields passed in.
    Creates category 1 ("food") first; when it already exists that call just gets a 409."""
    client.post("/categories/add", data={"name": "food"})
    return client.post("/expenses/add", data={**VALID, **changes})


def test_list_page_loads(client):
    response = client.get("/expenses")
    assert response.status_code == 200
    assert "My Expenses" in response.text


# --- happy paths ---

def test_add_expense(client):
    response = add(client)
    assert response.status_code == 303                 # redirect back to the list
    assert response.headers["location"] == "/expenses"
    assert "Pizza" in client.get("/expenses").text


def test_edit_expense(client):
    add(client)
    response = client.post("/expenses/1/edit", data={**VALID, "title": "Burger"})
    assert response.status_code == 303
    page = client.get("/expenses").text
    assert "Burger" in page
    assert "Pizza" not in page


def test_delete_expense(client):
    add(client)
    response = client.post("/expenses/1/delete")
    assert response.status_code == 303
    assert "Pizza" not in client.get("/expenses").text


# --- 404: the id does not exist ---

def test_edit_page_missing_id(client):
    assert client.get("/expenses/999/edit").status_code == 404


def test_save_edit_missing_id(client):
    assert client.post("/expenses/999/edit", data=VALID).status_code == 404


def test_delete_missing_id(client):
    assert client.post("/expenses/999/delete").status_code == 404


# --- 422: bad input is rejected and nothing is saved ---

def test_rejects_bad_input(client):
    bad_inputs = [
        {"price": "-5"},
        {"price": "0"},
        {"price": "abc"},
        {"price": "inf"},
        {"title": "   "},
        {"category_id": ""},
        {"category_id": "abc"},
        {"spent_on": "2026-02-30"},
        {"spent_on": "yesterday"},
    ]
    for change in bad_inputs:
        assert add(client, **change).status_code == 422, change
    assert "Pizza" not in client.get("/expenses").text  # none of them got saved


def test_edit_rejects_bad_input(client):
    add(client)
    assert client.post("/expenses/1/edit", data={**VALID, "price": "-1"}).status_code == 422


# --- F2: categories ---

def test_dropdown_add_flow(client):
    assert client.post("/categories/add", data={"name": "Food"}).status_code == 303
    assert '<option value="1">Food</option>' in client.get("/expenses").text
    assert client.post("/expenses/add", data=VALID).status_code == 303
    page = client.get("/expenses").text
    assert "Pizza" in page and "Food" in page  # category name comes through the JOIN


def test_duplicate_category_rejected(client):
    client.post("/categories/add", data={"name": "Food"})
    assert client.post("/categories/add", data={"name": "food"}).status_code == 409  # NOCASE
    assert client.post("/categories/add", data={"name": "   "}).status_code == 422


def test_unknown_category_rejected(client):
    assert add(client, category_id="99").status_code == 409
    assert "Pizza" not in client.get("/expenses").text


def test_cannot_delete_category_in_use(client):
    add(client)
    assert client.post("/categories/1/delete").status_code == 409
    client.post("/expenses/1/delete")
    assert client.post("/categories/1/delete").status_code == 303


def test_delete_missing_category(client):
    assert client.post("/categories/999/delete").status_code == 404


def test_migration_keeps_old_categories(tmp_path, monkeypatch):
    # build a database as it was before F2 (migrations 1-2), with free-text categories
    monkeypatch.setattr(main, "DB_PATH", str(tmp_path / "old.db"))
    all_migrations = main.MIGRATIONS
    monkeypatch.setattr(main, "MIGRATIONS", all_migrations[:2])
    main.run_migrations()
    conn = sqlite3.connect(main.DB_PATH)
    conn.executemany("INSERT INTO expenses (title, price, category, spent_on) VALUES (?, ?, ?, ?)", [
        ("Pizza", 12.5, "food", "2026-11-01"),
        ("Bus", 2.0, "Transport ", "2026-11-02"),
        ("Burger", 8.0, "Food", "2026-11-03"),
    ])
    conn.commit()
    conn.close()

    monkeypatch.setattr(main, "MIGRATIONS", all_migrations)
    main.run_migrations()

    conn = main.get_conn()
    rows = conn.execute("""SELECT e.id, e.title, c.name FROM expenses e
                           JOIN categories c ON c.id = e.category_id ORDER BY e.id""").fetchall()
    names = [r[0] for r in conn.execute("SELECT name FROM categories ORDER BY name")]
    conn.close()
    assert [tuple(r) for r in rows] == [(1, "Pizza", "food"), (2, "Bus", "Transport"), (3, "Burger", "food")]
    assert names == ["food", "Transport"]


# --- F3: filter and search ---

def seed(client):
    """food = category 1, transport = category 2; four expenses across October and November."""
    client.post("/categories/add", data={"name": "food"})
    client.post("/categories/add", data={"name": "transport"})
    for title, price, cat, day in [("Pizza", "10", "1", "2026-11-05"), ("Pizza night", "20", "1", "2026-10-20"),
                                   ("Salad", "5", "1", "2026-11-10"), ("Bus", "2", "2", "2026-11-07")]:
        client.post("/expenses/add", data={"title": title, "price": price, "category_id": cat, "spent_on": day})


def shown(page):
    return {t for t in ["Pizza night", "Salad", "Bus"] if t in page} | ({"Pizza"} if "Pizza:" in page else set())


def test_filter_by_category(client):
    seed(client)
    page = client.get("/expenses?category=2").text
    assert shown(page) == {"Bus"}
    assert "Total spent: $2.0 " in page  # total covers filtered rows only


def test_filter_by_date_range(client):
    seed(client)
    assert shown(client.get("/expenses?from=2026-11-06").text) == {"Bus", "Salad"}
    assert shown(client.get("/expenses?to=2026-11-05").text) == {"Pizza", "Pizza night"}


def test_search_title(client):
    seed(client)
    assert shown(client.get("/expenses?q=PIZZA").text) == {"Pizza", "Pizza night"}


def test_filters_combine(client):
    seed(client)
    page = client.get("/expenses?category=1&from=2026-11-01&to=2026-11-30&q=pizza").text
    assert shown(page) == {"Pizza"}
    assert "Total spent: $10.0 " in page


def test_empty_filters_show_everything(client):
    seed(client)  # what the filter form sends when every field is blank
    assert shown(client.get("/expenses?category=&from=&to=&q=").text) == {"Pizza", "Pizza night", "Salad", "Bus"}


# --- F4: monthly summary ---

def test_monthly_report_totals(client):
    client.post("/categories/add", data={"name": "food"})
    client.post("/categories/add", data={"name": "transport"})
    for title, price, cat, day in [("Pizza", "10", "1", "2026-11-01"), ("Salad", "5.25", "1", "2026-11-30"),
                                   ("Bus", "2", "2", "2026-11-07"), ("Taxi", "1.5", "2", "2026-11-15"),
                                   ("October", "100", "1", "2026-10-31"), ("December", "100", "1", "2026-12-01")]:
        client.post("/expenses/add", data={"title": title, "price": price, "category_id": cat, "spent_on": day})
    page = client.get("/reports?month=2026-11").text
    # by hand: food 10 + 5.25 = 15.25, transport 2 + 1.5 = 3.50, total 18.75 (Oct 31 and Dec 1 left out)
    assert "Total spent: $18.75" in page
    assert "<td>food</td><td>2</td><td>$15.25</td>" in page
    assert "<td>transport</td><td>2</td><td>$3.50</td>" in page


def test_report_prev_next_links(client):
    page = client.get("/reports?month=2026-01").text
    assert "month=2025-12" in page and "month=2026-02" in page
    page = client.get("/reports?month=2026-12").text
    assert "month=2026-11" in page and "month=2027-01" in page


def test_report_defaults_to_this_month(client):
    from datetime import date
    page = client.get("/reports").text
    assert f"Monthly report: {date.today():%Y-%m}" in page
    assert "No expenses this month." in page


def test_report_rejects_bad_month(client):
    for bad in ["2026-13", "2026-1", "abc"]:
        assert client.get(f"/reports?month={bad}").status_code == 422, bad


# --- F5: budgets ---

def test_over_budget_flagged(client):
    client.post("/categories/add", data={"name": "food"})
    client.post("/categories/add", data={"name": "transport"})
    client.post("/categories/add", data={"name": "rent"})
    assert client.post("/budgets/1", data={"monthly_limit": "10"}).status_code == 303
    client.post("/budgets/2", data={"monthly_limit": "50"})
    client.post("/budgets/3", data={"monthly_limit": "500"})
    client.post("/expenses/add", data={"title": "Pizza", "price": "12", "category_id": "1", "spent_on": "2026-11-05"})
    client.post("/expenses/add", data={"title": "Bus", "price": "2", "category_id": "2", "spent_on": "2026-11-05"})
    page = client.get("/reports?month=2026-11").text
    rows = {line.split("</td>")[0].split("<td>")[-1]: line for line in page.splitlines() if "<td>" in line}
    assert "Over budget" in rows["food"]               # 12 > 10
    assert "Over budget" not in rows["transport"]      # 2 <= 50
    assert "$0.00</td><td>$500.00" in rows["rent"]     # budget shown even with no spending


def test_budget_update_and_remove(client):
    client.post("/categories/add", data={"name": "food"})
    client.post("/budgets/1", data={"monthly_limit": "10"})
    client.post("/budgets/1", data={"monthly_limit": "25"})   # second save updates, not duplicates
    assert 'value="25.0"' in client.get("/budgets").text
    client.post("/budgets/1", data={"monthly_limit": ""})     # blank removes
    assert 'value=""' in client.get("/budgets").text


def test_budget_rejects_bad_input(client):
    client.post("/categories/add", data={"name": "food"})
    for bad in ["0", "-5", "abc", "inf"]:
        assert client.post("/budgets/1", data={"monthly_limit": bad}).status_code == 422, bad
    assert client.post("/budgets/99", data={"monthly_limit": "10"}).status_code == 409  # unknown category


def test_delete_category_removes_its_budget(client):
    client.post("/categories/add", data={"name": "food"})
    client.post("/budgets/1", data={"monthly_limit": "10"})
    assert client.post("/categories/1/delete").status_code == 303


# --- F6: JSON API ---

API_VALID = {"title": "Pizza", "price": 12.5, "category_id": 1, "spent_on": "2026-11-20"}


def api_add(client, **changes):
    client.post("/categories/add", data={"name": "food"})
    return client.post("/api/expenses", json={**API_VALID, **changes})


def test_api_create_and_get(client):
    response = api_add(client)
    assert response.status_code == 201
    expected = {"id": 1, "title": "Pizza", "price": 12.5, "category_id": 1, "category": "food", "spent_on": "2026-11-20"}
    assert response.json() == expected
    assert client.get("/api/expenses/1").json() == expected
    assert client.get("/api/expenses/999").status_code == 404


def test_api_list_uses_filters(client):
    api_add(client)
    api_add(client, title="Salad", spent_on="2026-10-01")
    assert [e["title"] for e in client.get("/api/expenses").json()] == ["Pizza", "Salad"]  # newest first
    assert [e["title"] for e in client.get("/api/expenses?from=2026-11-01&q=piz").json()] == ["Pizza"]


def test_api_update(client):
    api_add(client)
    response = client.put("/api/expenses/1", json={**API_VALID, "title": "Burger"})
    assert response.status_code == 200 and response.json()["title"] == "Burger"
    assert client.put("/api/expenses/999", json=API_VALID).status_code == 404


def test_api_delete(client):
    api_add(client)
    assert client.delete("/api/expenses/1").status_code == 204
    assert client.delete("/api/expenses/1").status_code == 404


def test_api_validation(client):
    assert api_add(client, price=-1).status_code == 422
    assert api_add(client, spent_on="2026-02-30").status_code == 422
    assert api_add(client, category_id=99).status_code == 409
    assert client.get("/api/expenses").json() == []


def test_api_monthly_report(client):
    api_add(client)
    api_add(client, price=7.5, spent_on="2026-11-02")
    client.post("/budgets/1", data={"monthly_limit": "15"})
    assert client.get("/api/reports/monthly?month=2026-11").json() == {
        "month": "2026-11", "prev_month": "2026-10", "next_month": "2026-12", "total": 20.0,
        "categories": [{"name": "food", "n": 2, "total": 20.0, "monthly_limit": 15.0}],
    }
    assert client.get("/api/reports/monthly?month=nope").status_code == 422


def test_docs_list_every_endpoint(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert {"/api/expenses", "/api/expenses/{expense_id}", "/api/reports/monthly"} <= set(paths)


def test_reports_page_has_charts(client):
    page = client.get("/reports?month=2026-11").text
    assert 'id="by-category"' in page and 'id="by-month"' in page
    assert '["2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11"]' in page
