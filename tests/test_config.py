from app import create_app
from config import TestConfig
from models import Shift, db


def test_testing_config_ignores_database_url(monkeypatch, tmp_path):
    real = tmp_path / "real.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{real}")

    app = create_app(TestConfig)

    assert app.config["SQLALCHEMY_DATABASE_URI"] == "sqlite:///:memory:"
    assert not real.exists()


def test_testing_config_ignores_secret_key_env(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "from-env")

    assert create_app(TestConfig).config["SECRET_KEY"] == "test_key"


def test_normal_config_still_uses_environment(monkeypatch, tmp_path):
    target = tmp_path / "configured.db"
    monkeypatch.setenv("LOCAL_DEV", "1")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{target}")
    monkeypatch.setenv("SECRET_KEY", "from-env")

    app = create_app()

    assert app.config["SQLALCHEMY_DATABASE_URI"] == f"sqlite:///{target}"
    assert app.config["SECRET_KEY"] == "from-env"
    assert target.exists()
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


def test_each_app_gets_its_own_database():
    first = create_app(TestConfig)
    with first.app_context():
        db.session.add(Shift())
        db.session.commit()

    second = create_app(TestConfig)
    with second.app_context():
        assert Shift.query.count() == 0
