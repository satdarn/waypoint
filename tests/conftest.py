from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from app import db as dbmod


class FakeClock:
    """Injectable clock. Tests never depend on the wall clock or real sleeps."""

    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)


@pytest.fixture
def clock():
    # 2026-10-21 12:00 in America/Los_Angeles (PDT, UTC-7)
    return FakeClock(datetime(2026, 10, 21, 19, 0, tzinfo=timezone.utc))


@pytest.fixture
def make_app(tmp_path, clock):
    """Factory for an app bound to an isolated temp database."""

    def factory(migrate=True, **overrides):
        config = {
            "TESTING": True,
            "DATABASE": str(tmp_path / "test.db"),
            "TIMEZONE": "America/Los_Angeles",
            "CLOCK": clock,
        }
        config.update(overrides)
        app = create_app(config)
        if migrate:
            conn = dbmod.connect(app.config["DATABASE"], app.config["TZ"])
            dbmod.migrate(conn)
            conn.close()
        return app

    return factory


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def conn(app):
    """Direct connection to the test database, for assertions on stored data."""
    connection = dbmod.connect(app.config["DATABASE"], app.config["TZ"])
    yield connection
    connection.close()
