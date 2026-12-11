from datetime import timedelta


class Config:
    # SECRET_KEY, APP_PASSWORD, DATABASE_URL and LOCAL_DEV come from the environment in create_app
    SQLALCHEMY_DATABASE_URI = 'sqlite:///sales_tracker.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    PERMANENT_SESSION_LIFETIME = timedelta(days=90)  # Renewed on every visit
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'


class TestConfig(Config):
    # In-memory database, isolated to each app instance
    TESTING = True
    SECRET_KEY = 'test_key'
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
