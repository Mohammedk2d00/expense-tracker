import os

# Must happen BEFORE "import main": main.py runs the migrations as soon as it is imported.
# ":memory:" is a throwaway in-memory database, so importing main never touches tracker.db.
os.environ["DB_PATH"] = ":memory:"

import pytest
from fastapi.testclient import TestClient

import main


# A fixture is setup code pytest runs before each test that asks for it by name.
# Any test with a "client" parameter gets a fresh, empty database and a fake browser.
@pytest.fixture
def client(tmp_path, monkeypatch):
    # tmp_path = a new empty folder pytest creates for this one test
    monkeypatch.setattr(main, "DB_PATH", str(tmp_path / "test.db"))
    main.run_migrations()
    # TestClient sends requests straight to the app, no server needed.
    # follow_redirects=False so tests can check the 303 redirect itself.
    return TestClient(main.app, follow_redirects=False)
