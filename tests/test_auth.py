import pytest

import auth
from app import create_app
from config import TestConfig
from models import Shift
from seed_data import seed_data

PASSWORD = "correct horse battery"
SECRET = "s" * 32


class LockedConfig(TestConfig):
    APP_PASSWORD = PASSWORD


@pytest.fixture
def locked():
    return create_app(LockedConfig)


def sign_in(client, password=PASSWORD):
    return client.post("/login", data={"password": password})


@pytest.fixture
def online_env(monkeypatch, tmp_path):
    """The environment a host would provide."""
    monkeypatch.delenv("LOCAL_DEV", raising=False)
    monkeypatch.delenv("FLASK_DEBUG", raising=False)
    monkeypatch.setenv("APP_PASSWORD", PASSWORD)
    monkeypatch.setenv("SECRET_KEY", SECRET)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'live.db'}")
    return monkeypatch


def test_every_page_needs_sign_in(locked):
    client = locked.test_client()
    open_to_all = {"login", "static"}

    for rule in locked.url_map.iter_rules():
        if rule.endpoint in open_to_all:
            continue
        method = "POST" if "POST" in rule.methods else "GET"
        response = client.open(rule.rule, method=method, json={} if method == "POST" else None)
        if rule.rule.startswith("/api/"):
            assert response.status_code == 401, rule.rule
        else:
            assert response.status_code == 302, rule.rule
            assert response.location == "/login", rule.rule
    with locked.app_context():
        assert Shift.query.count() == 0


def test_right_password_signs_in_and_stays_signed_in(locked):
    client = locked.test_client()

    response = sign_in(client)

    assert response.location == "/"
    cookie = response.headers["Set-Cookie"]
    assert "Expires=" in cookie and "HttpOnly" in cookie and "SameSite=Lax" in cookie
    assert client.get("/").status_code == 200
    assert client.get("/api/stats").status_code == 200


@pytest.mark.parametrize("guess", ["", "wrong", "pässwörd", PASSWORD + " "])
def test_wrong_password_is_refused(locked, guess):
    client = locked.test_client()

    assert sign_in(client, guess).status_code == 401
    assert client.get("/api/stats").status_code == 401


def test_too_many_wrong_guesses_block_new_sign_ins_for_a_while(locked, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: now[0])
    phone = locked.test_client()
    sign_in(phone)
    for _ in range(auth.MAX_WRONG_GUESSES):
        assert sign_in(locked.test_client(), "wrong").status_code == 401

    assert sign_in(locked.test_client()).status_code == 429
    assert phone.get("/api/stats").status_code == 200

    now[0] += auth.GUESS_WINDOW_SECONDS + 1
    assert sign_in(locked.test_client()).status_code == 302


def test_sign_out(locked):
    client = locked.test_client()
    sign_in(client)

    client.post("/logout")

    assert client.get("/api/stats").status_code == 401


def test_changing_the_password_signs_devices_out(locked):
    client = locked.test_client()
    sign_in(client)

    locked.config["APP_PASSWORD"] = "a different password"

    assert client.get("/api/stats").status_code == 401


def test_starts_online_with_password_and_key(online_env):
    app = create_app()

    assert app.config["SESSION_COOKIE_SECURE"] is True
    assert app.test_client().get("/api/stats").status_code == 401


@pytest.mark.parametrize(
    "name, value, message",
    [
        ("APP_PASSWORD", None, "APP_PASSWORD"),
        ("APP_PASSWORD", "short", "APP_PASSWORD"),
        ("SECRET_KEY", None, "SECRET_KEY"),
        ("SECRET_KEY", "dev_key", "SECRET_KEY"),
        ("FLASK_DEBUG", "1", "debug"),
    ],
)
def test_refuses_to_start_online_when_unsafe(online_env, name, value, message):
    if value is None:
        online_env.delenv(name)
    else:
        online_env.setenv(name, value)

    with pytest.raises(auth.UnsafeConfigError, match=message):
        create_app()


def test_local_mode_only_answers_this_computer(online_env):
    online_env.setenv("LOCAL_DEV", "1")
    online_env.delenv("APP_PASSWORD")
    client = create_app().test_client()

    assert client.get("/api/stats").status_code == 200
    elsewhere = client.get("/api/stats", environ_base={"REMOTE_ADDR": "192.168.1.20"})
    assert elsewhere.status_code == 403


def test_seeding_refuses_to_touch_the_live_database(online_env):
    app = create_app()
    client = app.test_client()
    client.post("/login", data={"password": PASSWORD}, base_url="https://localhost")
    client.post("/api/shift/start", json={"client_id": "f" * 32}, base_url="https://localhost")

    with pytest.raises(SystemExit, match="Not seeding"):
        seed_data(app)

    with app.app_context():
        assert Shift.query.count() == 1
