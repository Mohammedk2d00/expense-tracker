# Monthly plan: expected income - money assigned to budgets = left to assign. Expected income is the total of the
# repeating income items unless the person typed their own. conftest fixes the rate at 1,500 IQD per USD.
from test_users import add_guest, sign_in_guest


def category(c, name, kind="spending"):
    return c.post("/api/categories", json={"name": name, "kind": kind}).json()["id"]


def repeat(c, kind, amount, currency, category_id=None):
    r = c.post("/api/recurring", json={"kind": kind, "title": "x", "amount": amount, "currency": currency,
                                       "category_id": category_id, "day": 1, "next_month": "2026-12"})
    assert r.status_code == 201, r.text


def plan(c):
    r = c.get("/api/plan")
    assert r.status_code == 200, r.text
    return r.json()


def test_empty_plan(client):
    assert plan(client) == {"currency": "USD", "expected_income": 0, "expected_source": "repeating", "repeating_income": 0,
                            "assigned": 0, "left_to_assign": 0}


def test_expected_income_comes_from_repeating_income(client):
    food, rent, car = category(client, "Food"), category(client, "Rent"), category(client, "Car fund", "savings")
    repeat(client, "income", 1200, "USD")
    repeat(client, "income", 300000, "IQD")              # 200 USD
    repeat(client, "expense", 999, "USD", food)          # repeating expenses are not income
    client.put(f"/api/budgets/{food}", json={"monthly_limit": 300, "currency": "USD"})
    client.put(f"/api/budgets/{rent}", json={"monthly_limit": 750000, "currency": "IQD"})   # 500 USD
    client.put(f"/api/budgets/{car}", json={"monthly_limit": 100, "currency": "USD"})       # savings get a job too
    assert plan(client) == {"currency": "USD", "expected_income": 1400, "expected_source": "repeating",
                            "repeating_income": 1400, "assigned": 900, "left_to_assign": 500}


def test_own_expected_income_and_back(client):
    food = category(client, "Food")
    repeat(client, "income", 1200, "USD")
    client.put(f"/api/budgets/{food}", json={"monthly_limit": 2500, "currency": "USD"})
    r = client.put("/api/plan", json={"expected_income": 3000000, "currency": "IQD"})   # 2,000 USD
    assert r.status_code == 200, r.text
    assert r.json()["expected_income"] == 2000 and r.json()["expected_source"] == "typed"
    assert r.json()["left_to_assign"] == -500                                          # more assigned than expected
    assert client.put("/api/plan", json={"expected_income": None}).json()["expected_income"] == 1200
    assert plan(client)["expected_source"] == "repeating"


def test_shown_in_the_main_currency(client):
    repeat(client, "income", 1000, "USD")
    client.put("/api/currency", json={"main_currency": "IQD", "rate_override": None})
    p = plan(client)
    assert (p["currency"], p["expected_income"]) == ("IQD", 1500000)


def test_rules(client):
    for bad in [{"expected_income": -1, "currency": "USD"}, {"expected_income": 1.234, "currency": "USD"},
                {"expected_income": 10, "currency": "EUR"}]:
        assert client.put("/api/plan", json=bad).status_code == 422, bad


def test_private_per_person(client):
    repeat(client, "income", 1200, "USD")
    client.put("/api/plan", json={"expected_income": 5000, "currency": "USD"})
    add_guest(client)
    assert plan(sign_in_guest())["expected_income"] == 0
