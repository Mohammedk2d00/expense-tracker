# Repeating entries (rent, salary, internet): set up once, then each month's one shows as due and is added with a tap.
import sqlite3

from app import db as database
from test_users import add_guest, sign_in_guest

RENT = {"kind": "expense", "title": "Rent", "amount": 500000, "currency": "IQD", "day": 31, "next_month": "2026-02"}


def food(c):
    return c.post("/api/categories", json={"name": "Home"}).json()["id"]


def rent(c, **changes):
    r = c.post("/api/recurring", json={**RENT, "category_id": food(c), **changes})
    assert r.status_code == 201, r.text
    return r.json()


def test_create_and_list(client):
    item = rent(client)
    assert item["next_due"] == "2026-02-28"            # day 31 falls on the last day of a shorter month
    assert item["amount"] == 500000 and item["category"] == "Home"
    assert [r["title"] for r in client.get("/api/recurring").json()] == ["Rent"]


def test_add_creates_the_entry_and_moves_on(client):
    item = rent(client)
    r = client.post(f"/api/recurring/{item['id']}/add", json={"month": "2026-02"})
    assert r.status_code == 200, r.text
    assert r.json()["next_month"] == "2026-03" and r.json()["next_due"] == "2026-03-31"
    [expense] = client.get("/api/expenses").json()
    assert (expense["title"], expense["price"], expense["currency"], expense["spent_on"]) == ("Rent", 500000, "IQD", "2026-02-28")
    # a double tap (or a stale page) can't add the same month twice
    assert client.post(f"/api/recurring/{item['id']}/add", json={"month": "2026-02"}).status_code == 409
    assert len(client.get("/api/expenses").json()) == 1


def test_add_with_a_different_amount_and_date(client):
    item = rent(client, amount=40, currency="USD", title="Electricity")
    r = client.post(f"/api/recurring/{item['id']}/add", json={"month": "2026-02", "amount": 47.5, "date": "2026-03-02"})
    assert r.status_code == 200, r.text
    [expense] = client.get("/api/expenses").json()
    assert (expense["price"], expense["spent_on"]) == (47.5, "2026-03-02")
    assert client.get("/api/recurring").json()[0]["amount"] == 40   # the usual amount stays
    bad = client.post(f"/api/recurring/{item['id']}/add", json={"month": "2026-03", "amount": 1.234})
    assert bad.status_code == 422                                    # cents only, like any expense


def test_skip_moves_on_without_an_entry(client):
    item = rent(client)
    r = client.post(f"/api/recurring/{item['id']}/skip", json={"month": "2026-02"})
    assert r.status_code == 200 and r.json()["next_month"] == "2026-03"
    assert client.get("/api/expenses").json() == []
    assert client.post(f"/api/recurring/{item['id']}/skip", json={"month": "2026-02"}).status_code == 409


def test_income(client):
    r = client.post("/api/recurring", json={"kind": "income", "title": "Salary", "amount": 1200, "currency": "USD",
                                            "day": 1, "next_month": "2026-12"})
    assert r.status_code == 201, r.text
    assert r.json()["category_id"] is None
    assert client.post(f"/api/recurring/{r.json()['id']}/add", json={"month": "2026-12"}).status_code == 200
    [income] = client.get("/api/incomes").json()
    assert (income["title"], income["amount"], income["received_on"]) == ("Salary", 1200, "2026-12-01")


def test_edit_and_delete(client):
    item = rent(client)
    changed = client.put(f"/api/recurring/{item['id']}", json={**RENT, "category_id": item["category_id"], "amount": 550000, "day": 5})
    assert changed.status_code == 200 and changed.json()["amount"] == 550000 and changed.json()["next_due"] == "2026-02-05"
    assert client.delete(f"/api/recurring/{item['id']}").status_code == 204
    assert client.get("/api/recurring").json() == []
    assert client.delete(f"/api/recurring/{item['id']}").status_code == 404


def test_rules(client):
    cid = food(client)
    for bad in [{"category_id": None}, {"day": 0}, {"day": 32}, {"next_month": "2026-13"}, {"amount": 0}, {"title": " "}]:
        assert client.post("/api/recurring", json={**RENT, "category_id": cid, **bad}).status_code == 422, bad
    assert client.post("/api/recurring", json={**RENT, "category_id": 999}).status_code == 404


def test_category_in_use_cannot_be_deleted(client):
    item = rent(client)
    assert client.delete(f"/api/categories/{item['category_id']}").status_code == 409


def test_private_per_person(client):
    item = rent(client)
    add_guest(client)
    guest = sign_in_guest()
    assert guest.get("/api/recurring").json() == []
    assert guest.post(f"/api/recurring/{item['id']}/add", json={"month": "2026-02"}).status_code == 404
    assert guest.post(f"/api/recurring/{item['id']}/skip", json={"month": "2026-02"}).status_code == 404
    assert guest.put(f"/api/recurring/{item['id']}", json={**RENT, "category_id": None, "kind": "income"}).status_code == 404
    assert guest.delete(f"/api/recurring/{item['id']}").status_code == 404
    # nor use someone else's category
    assert guest.post("/api/recurring", json={**RENT, "category_id": item["category_id"]}).status_code == 404


def test_deleting_a_person_deletes_their_repeating_items(client):
    guest_id = add_guest(client)
    rent(sign_in_guest())
    assert client.delete(f"/api/users/{guest_id}").status_code == 204
    db = sqlite3.connect(database.DB_PATH)
    assert db.execute("SELECT COUNT(*) FROM recurring").fetchone()[0] == 0
