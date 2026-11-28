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
