from app.db import get_db

from .conftest import dev_code

REG = {"name": "Oila Market", "sector": "savdo", "email": "ali@gmail.com", "password": "Parol123", "password2": "Parol123"}


def test_register_requires_gmail_code(client):
    r = client.post("/royxatdan-otish/savdo", data=REG, follow_redirects=True)
    assert r.request.path == "/tasdiqlash"
    assert client.get("/panel/").status_code == 302
    r = client.post("/tasdiqlash", data={"code": "000000" if dev_code(r) != "000000" else "111111"}, follow_redirects=True)
    assert r.request.path == "/tasdiqlash"
    assert client.get("/panel/").status_code == 302


def test_full_register_login_flow(client, app):
    r = client.post("/royxatdan-otish/savdo", data=REG, follow_redirects=True)
    r = client.post("/tasdiqlash", data={"code": dev_code(r)}, follow_redirects=True)
    assert r.request.path == "/panel/"
    assert "Oila Market" in r.get_data(as_text=True)
    client.post("/chiqish")
    assert client.get("/panel/").status_code == 302

    # login: correct password still needs a fresh Gmail code
    r = client.post("/kirish/savdo", data={"email": "ali@gmail.com", "password": "Parol123"}, follow_redirects=True)
    assert r.request.path == "/tasdiqlash"
    assert client.get("/panel/").status_code == 302
    r = client.post("/tasdiqlash", data={"code": dev_code(r)}, follow_redirects=True)
    assert r.request.path == "/panel/"


def test_wrong_password_and_lockout(client):
    r = client.post("/royxatdan-otish/savdo", data=REG, follow_redirects=True)
    client.post("/tasdiqlash", data={"code": dev_code(r)})
    client.post("/chiqish")
    for _ in range(5):
        r = client.post("/kirish/savdo", data={"email": "ali@gmail.com", "password": "xato12345"}, follow_redirects=True)
        assert r.request.path == "/kirish/savdo"
    r = client.post("/kirish/savdo", data={"email": "ali@gmail.com", "password": "Parol123"}, follow_redirects=True)
    assert "Juda ko" in r.get_data(as_text=True)


def test_code_attempt_limit(client):
    r = client.post("/royxatdan-otish/savdo", data=REG, follow_redirects=True)
    code = dev_code(r)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        client.post("/tasdiqlash", data={"code": wrong})
    r = client.post("/tasdiqlash", data={"code": code}, follow_redirects=True)
    assert r.request.path != "/panel/"


def test_password_reset(client):
    r = client.post("/royxatdan-otish/savdo", data=REG, follow_redirects=True)
    client.post("/tasdiqlash", data={"code": dev_code(r)})
    client.post("/chiqish")
    r = client.post("/parolni-tiklash/savdo", data={"email": "ali@gmail.com"}, follow_redirects=True)
    r = client.post("/tasdiqlash", data={"code": dev_code(r)}, follow_redirects=True)
    assert r.request.path == "/yangi-parol"
    client.post("/yangi-parol", data={"password": "Yangi456", "password2": "Yangi456"}, follow_redirects=True)
    r = client.post("/kirish/savdo", data={"email": "ali@gmail.com", "password": "Parol123"}, follow_redirects=True)
    assert r.request.path == "/kirish/savdo"
    r = client.post("/kirish/savdo", data={"email": "ali@gmail.com", "password": "Yangi456"}, follow_redirects=True)
    assert r.request.path == "/tasdiqlash"


def test_codes_are_not_stored_in_plaintext(client, app):
    r = client.post("/royxatdan-otish/savdo", data=REG, follow_redirects=True)
    code = dev_code(r)
    with app.app_context():
        row = get_db().execute("SELECT code_hash FROM email_codes").fetchone()
    assert code not in row["code_hash"]


def test_weak_password_rejected(client):
    r = client.post("/royxatdan-otish/savdo", data={**REG, "password": "123", "password2": "123"}, follow_redirects=True)
    assert r.request.path == "/royxatdan-otish/savdo"
