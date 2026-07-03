"""Application configuration.

Everything configurable is read from environment variables with sensible
defaults, following the 12-factor app methodology (https://12factor.net/config).
This is what lets the exact same code run on a laptop (SQLite), in Docker
Compose (PostgreSQL) and in CI — only the environment changes, never the code.
"""
import os


class Config:
    # Used by Flask to sign session cookies. The default is fine for local
    # development but MUST be overridden in any real deployment.
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-not-a-secret")

    # SQLAlchemy connection string. Defaults to a local SQLite file so the app
    # runs with zero setup; Docker Compose overrides this to point at Postgres.
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///monitor.db")

    # Disables an old Flask-SQLAlchemy event system that wastes memory.
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # How often the background worker pings every enabled host.
    PING_INTERVAL_SECONDS = int(os.environ.get("PING_INTERVAL_SECONDS", "30"))

    # How long a single ping waits for a reply before declaring the host down.
    PING_TIMEOUT_SECONDS = int(os.environ.get("PING_TIMEOUT_SECONDS", "2"))

    # Hosts seeded into an empty database, format: "Name=address,Name=address".
    DEFAULT_HOSTS = os.environ.get(
        "DEFAULT_HOSTS",
        "Google DNS=8.8.8.8,Cloudflare DNS=1.1.1.1",
    )

    # Optional webhook (e.g. Discord/Slack) that receives up/down alerts.
    # Empty string means "webhook alerts disabled".
    ALERT_WEBHOOK_URL = os.environ.get("ALERT_WEBHOOK_URL", "")
