"""Shared pytest fixtures.

Each test gets a brand-new app wired to an in-memory SQLite database, so
tests are fast, isolated and need no external services.
"""
import pytest

from app import create_app


@pytest.fixture()
def app():
    return create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        # No seeded hosts — every test starts from an empty database.
        "DEFAULT_HOSTS": "",
        "ALERT_WEBHOOK_URL": "",
    })


@pytest.fixture()
def client(app):
    """Flask test client: make HTTP requests without running a server."""
    return app.test_client()
