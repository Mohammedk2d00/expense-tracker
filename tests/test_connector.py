"""The Claude app's read-only connector at /mcp: key handling, privacy between people, and the tools themselves."""

import json

from test_users import GUEST, add_guest, seed, sign_in_guest

MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Origin": "https://claude.ai"}


def call(c, key, method, params=None):
    headers = {**MCP_HEADERS, **({"Authorization": f"Bearer {key}"} if key else {})}
    return c.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


def tool(c, key, name, **arguments):
    r = call(c, key, "tools/call", {"name": name, "arguments": arguments})
    assert r.status_code == 200, r.text
    return r.json()["result"]


def data(result):
    """What Claude gets back: structured content for lists, JSON text for objects."""
    return result["structuredContent"]["result"] if "structuredContent" in result else json.loads(result["content"][0]["text"])


def test_connector_needs_a_valid_key(client):
    with client:  # starts the app's lifespan, which runs the connector
        assert call(client, None, "tools/list").status_code == 401
        assert call(client, "et_wrong", "tools/list").status_code == 401
        assert "event-stream" not in client.get("/mcp").headers.get("content-type", "")  # POST only: no endless GET stream
        assert client.get("/api/connector").json()["key"] is None
        key = client.post("/api/connector").json()["key"]
        assert key.startswith("et_") and client.get("/api/connector").json()["key"]["created_at"] > 0
        names = {t["name"] for t in call(client, key, "tools/list").json()["result"]["tools"]}
        assert names == {"monthly_report", "trend", "alerts", "budget_plan", "goals_and_repeating", "settings",
                         "expenses", "incomes"}  # read-only: nothing that adds, edits or deletes

        new = client.post("/api/connector").json()["key"]  # a new key replaces the old one
        assert call(client, key, "tools/list").status_code == 401
        assert call(client, new, "tools/list").status_code == 200
        assert client.delete("/api/connector").status_code == 204
        assert call(client, new, "tools/list").status_code == 401
        events = [e["event"] for e in client.get("/api/auth/activity").json()]
        assert events[:3] == ["connector_key_revoked", "connector_key_created", "connector_key_created"]


def test_connector_reads_only_its_owners_data(client):
    add_guest(client)
    guest = sign_in_guest()
    seed(client, "owner")
    seed(guest, GUEST)
    assert guest.post("/api/connector").status_code == 403  # only the admin can make a key ("just my finances")
    with client:
        key = client.post("/api/connector").json()["key"]
        titles = [e["title"] for e in data(tool(client, key, "expenses"))]
        assert titles == ["owner lunch"]
        assert [i["title"] for i in data(tool(client, key, "incomes"))] == ["owner salary"]
        report = data(tool(client, key, "monthly_report", month="2026-11"))
        assert (report["total"], report["income"], report["left"]) == (10, 100, 90)
        budget = data(tool(client, key, "budget_plan"))
        assert [b["monthly_limit"] for b in budget["budgets"]] == [50]
        for name in ("trend", "alerts", "goals_and_repeating", "settings"):
            assert tool(client, key, name)["isError"] is False, name
        assert tool(client, key, "monthly_report", month="2026-13")["isError"] is True  # inputs are checked


def test_cross_site_check_still_guards_the_api(client):
    r = client.post("/api/categories", json={"name": "x"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
