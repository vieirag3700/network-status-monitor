"""HTTP routes: the dashboard page, a health check and a small JSON API."""
from flask import Blueprint, current_app, jsonify, render_template, request
from sqlalchemy import text

from .models import db, Alert, Host, PingResult

bp = Blueprint("main", __name__)


@bp.get("/")
def index():
    """Dashboard page. All live data is fetched by app.js via the JSON API."""
    return render_template(
        "index.html",
        interval=current_app.config["PING_INTERVAL_SECONDS"],
    )


@bp.get("/health")
def health():
    """Health check used by the Docker HEALTHCHECK and the CI smoke test.

    Verifies the app can actually reach its database — a web server that is
    up but cannot query the DB is not 'healthy'.
    """
    try:
        db.session.execute(text("SELECT 1"))
    except Exception:
        return jsonify(status="error", database="unreachable"), 503
    return jsonify(status="ok", database="connected")


@bp.get("/api/hosts")
def list_hosts():
    hosts = Host.query.order_by(Host.name).all()
    return jsonify([h.to_dict() for h in hosts])


@bp.post("/api/hosts")
def add_host():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    address = (data.get("address") or "").strip()

    if not name or not address:
        return jsonify(error="'name' and 'address' are required"), 400
    if Host.query.filter_by(address=address).first():
        return jsonify(error=f"Host '{address}' is already monitored"), 409

    host = Host(name=name, address=address)
    db.session.add(host)
    db.session.commit()
    return jsonify(host.to_dict()), 201


@bp.delete("/api/hosts/<int:host_id>")
def delete_host(host_id):
    host = db.session.get(Host, host_id)
    if host is None:
        return jsonify(error="Host not found"), 404
    db.session.delete(host)  # cascades to its ping history and alerts
    db.session.commit()
    return jsonify(deleted=host_id)


@bp.get("/api/hosts/<int:host_id>/history")
def host_history(host_id):
    host = db.session.get(Host, host_id)
    if host is None:
        return jsonify(error="Host not found"), 404
    limit = min(request.args.get("limit", default=50, type=int), 500)
    results = (
        host.results.order_by(PingResult.checked_at.desc()).limit(limit).all()
    )
    return jsonify(
        host=host.to_dict(),
        history=[r.to_dict() for r in results],
    )


@bp.get("/api/alerts")
def list_alerts():
    limit = min(request.args.get("limit", default=20, type=int), 200)
    alerts = Alert.query.order_by(Alert.created_at.desc()).limit(limit).all()
    return jsonify([a.to_dict() for a in alerts])
