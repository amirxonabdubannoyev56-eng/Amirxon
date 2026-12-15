import re

import pytest

from app import create_app
from app.db import get_db


@pytest.fixture
def app(tmp_path):
    from app import auth
    auth._failed_logins.clear()
    app = create_app({"TESTING": True, "TESTING_NO_CSRF": True, "DATABASE": str(tmp_path / "t.db"),
                      "MAIL_USERNAME": None, "MAIL_PASSWORD": None})
    with app.app_context():
        get_db()
    return app


@pytest.fixture
def client(app):
    return app.test_client()


def dev_code(resp):
    m = re.search(r"rsatilmoqda: (\d{6})", resp.get_data(as_text=True))
    assert m, "dev code not shown"
    return m.group(1)


@pytest.fixture
def logged_in(client):
    def _login(sector="savdo", email="ali@gmail.com", password="Parol123"):
        r = client.post(f"/royxatdan-otish/{sector}", data={"name": "Test Biznes", "sector": sector, "email": email,
                                                             "password": password, "password2": password}, follow_redirects=True)
        r = client.post("/tasdiqlash", data={"code": dev_code(r)}, follow_redirects=True)
        assert "/panel" in r.request.path
        return client
    return _login
