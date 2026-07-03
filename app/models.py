"""Database models.

The `db` object lives here (not in __init__.py) so any module can import the
models without creating a circular import with the application factory.
"""
from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utcnow():
    """Timezone-aware UTC timestamp (datetime.utcnow() is deprecated)."""
    return datetime.now(timezone.utc)


class Host(db.Model):
    """A network host we monitor (router, server, public DNS, ...)."""

    __tablename__ = "hosts"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    address = db.Column(db.String(255), nullable=False, unique=True)
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    # Lifecycle: "unknown" (never checked) -> "online" / "offline"
    status = db.Column(db.String(10), nullable=False, default="unknown")
    last_checked = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    # cascade="all, delete-orphan": deleting a host also deletes its history
    # and alerts, so we never leave orphan rows behind.
    results = db.relationship(
        "PingResult", backref="host", cascade="all, delete-orphan", lazy="dynamic"
    )
    alerts = db.relationship(
        "Alert", backref="host", cascade="all, delete-orphan", lazy="dynamic"
    )

    def to_dict(self):
        """Serialize for the JSON API consumed by the frontend."""
        latest = self.results.order_by(PingResult.checked_at.desc()).first()
        return {
            "id": self.id,
            "name": self.name,
            "address": self.address,
            "enabled": self.enabled,
            "status": self.status,
            "last_checked": self.last_checked.isoformat() if self.last_checked else None,
            "latency_ms": latest.latency_ms if latest and latest.is_online else None,
        }


class PingResult(db.Model):
    """One ping check of one host — this table is the monitoring history."""

    __tablename__ = "ping_results"

    id = db.Column(db.Integer, primary_key=True)
    host_id = db.Column(db.Integer, db.ForeignKey("hosts.id"), nullable=False, index=True)
    checked_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    is_online = db.Column(db.Boolean, nullable=False)
    latency_ms = db.Column(db.Float)  # NULL when the host did not answer

    def to_dict(self):
        return {
            "checked_at": self.checked_at.isoformat(),
            "is_online": self.is_online,
            "latency_ms": self.latency_ms,
        }


class Alert(db.Model):
    """Raised when a host transitions online -> offline or offline -> online."""

    __tablename__ = "alerts"

    id = db.Column(db.Integer, primary_key=True)
    host_id = db.Column(db.Integer, db.ForeignKey("hosts.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    alert_type = db.Column(db.String(10), nullable=False)  # "down" | "up"
    message = db.Column(db.String(255), nullable=False)

    def to_dict(self):
        return {
            "id": self.id,
            "host_name": self.host.name,
            "created_at": self.created_at.isoformat(),
            "alert_type": self.alert_type,
            "message": self.message,
        }
