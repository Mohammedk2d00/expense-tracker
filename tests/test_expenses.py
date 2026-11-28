# Every test: 1) do something with the client, 2) assert what should be true.
# Each test starts with an empty database (see conftest.py), so the first expense always gets id 1.

VALID = {"title": "Pizza", "price": "12.50", "category": "food", "spent_on": "2026-11-20"}


def add(client, **changes):
    """Submit the add form with valid data, overriding any fields passed in."""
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
        {"category": ""},
        {"spent_on": "2026-02-30"},
        {"spent_on": "yesterday"},
    ]
    for change in bad_inputs:
        assert add(client, **change).status_code == 422, change
    assert "Pizza" not in client.get("/expenses").text  # none of them got saved


def test_edit_rejects_bad_input(client):
    add(client)
    assert client.post("/expenses/1/edit", data={**VALID, "price": "-1"}).status_code == 422
