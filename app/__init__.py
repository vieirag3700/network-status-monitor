"""Application factory.

The "app factory" pattern means we build the Flask app inside a function
instead of at import time. Benefits:
  * tests can create isolated apps with different configs (in-memory DB, etc.)
  * gunicorn, the dev server and the monitor worker all reuse the same factory
"""
from flask import Flask

from .config import Config
from .models import db, Host


def create_app(config_overrides=None):
    app = Flask(__name__)
    app.config.from_object(Config)

    # Overrides are applied AFTER the defaults, so tests can replace e.g. the
    # database URI before any connection is made.
    if config_overrides:
        app.config.update(config_overrides)

    db.init_app(app)

    from .routes import bp
    app.register_blueprint(bp)

    with app.app_context():
        # For a learning project we create tables directly. In a larger system
        # you would use migrations (Alembic / Flask-Migrate) instead.
        db.create_all()
        _seed_default_hosts(app)

    return app


def _seed_default_hosts(app):
    """Populate an empty database with the hosts from DEFAULT_HOSTS.

    Only runs when the hosts table is empty, so user-added hosts are never
    touched on restart.
    """
    if db.session.query(Host.id).first() is not None:
        return

    raw = app.config.get("DEFAULT_HOSTS", "") or ""
    for entry in (e.strip() for e in raw.split(",")):
        if not entry:
            continue
        if "=" in entry:
            name, address = (part.strip() for part in entry.split("=", 1))
        else:
            name = address = entry
        db.session.add(Host(name=name, address=address))
    db.session.commit()
