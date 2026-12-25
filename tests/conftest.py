import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import create_app  # noqa: E402


class Browser:
    """Test client that fills in the CSRF token the way a real form does."""

    def __init__(self, app):
        self.c = app.test_client()

    def get(self, url):
        return self.c.get(url)

    def post(self, url, data=None, page="/login"):
        self.c.get(page)
        with self.c.session_transaction() as s:
            token = s.get("csrf") or s.setdefault("csrf", "t" * 32)
        return self.c.post(url, data=dict(data or {}, csrf=token), follow_redirects=True)

    def join(self, email="a@example.com"):
        self.post("/register", {"name": "Asha", "email": email, "password": "correct-horse"})
        return self.post("/quiz", {f"q{i}": 0 for i in range(6)})

    def plan(self, **over):
        form = dict(destination="jaipur", origin="Delhi", style="budget", pace="balanced", days=3,
                    travellers=2, budget=40000, start="2027-01-10")
        r = self.post("/plan", dict(form, **over))
        ids = re.findall(r"/trips/(\d+)/spending", r.text)
        return r, int(ids[0]) if ids else None


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "t.db"), "SECRET_KEY": "test"})


@pytest.fixture
def browser(app):
    return Browser(app)


@pytest.fixture
def other(app):
    return Browser(app)
