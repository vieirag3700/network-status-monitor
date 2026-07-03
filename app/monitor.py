"""Background monitoring worker.

Pings every enabled host on a fixed interval, stores the result as history,
and raises an alert whenever a host changes state (online <-> offline).

It runs in two ways:
  * `python -m app.monitor`  -> dedicated worker process (how Docker Compose
    runs it, separate from the web server)
  * as a daemon thread inside the dev server (see run.py), so local
    development needs a single command
"""
import logging
import platform
import re
import subprocess
import threading
import time

import requests

from .models import db, Alert, Host, PingResult, utcnow

log = logging.getLogger("monitor")

# Matches "time=13.4 ms" (Linux/macOS) and "tempo=13ms" / "time=13ms"
# (Windows, including Portuguese locales).
LATENCY_RE = re.compile(r"(?:time|tempo)[=<]\s*([\d.]+)", re.IGNORECASE)


def ping_host(address, timeout_seconds=2):
    """Ping a host once. Returns (is_online, latency_ms).

    Uses the system `ping` binary because ICMP raw sockets require elevated
    privileges in Python; the ping binary ships with the right capabilities.
    """
    if platform.system().lower() == "windows":
        # Windows: -n = count, -w = timeout in MILLIseconds
        cmd = ["ping", "-n", "1", "-w", str(timeout_seconds * 1000), address]
    else:
        # Linux/macOS: -c = count, -W = timeout in seconds
        cmd = ["ping", "-c", "1", "-W", str(timeout_seconds), address]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            # Hard safety net in case the ping binary itself hangs.
            timeout=timeout_seconds + 2,
        )
    except (subprocess.TimeoutExpired, OSError):
        return False, None

    if result.returncode != 0:
        return False, None

    match = LATENCY_RE.search(result.stdout)
    latency = float(match.group(1)) if match else None
    return True, latency


def check_all(app):
    """Run one monitoring cycle: ping every enabled host and persist results."""
    with app.app_context():
        hosts = Host.query.filter_by(enabled=True).all()
        for host in hosts:
            is_online, latency = ping_host(
                host.address, app.config["PING_TIMEOUT_SECONDS"]
            )
            db.session.add(
                PingResult(host_id=host.id, is_online=is_online, latency_ms=latency)
            )

            new_status = "online" if is_online else "offline"
            # Alert only on real transitions; "unknown" means first check ever,
            # so going unknown -> offline on boot does not spam alerts.
            if host.status not in ("unknown", new_status):
                _raise_alert(app, host, new_status)

            host.status = new_status
            host.last_checked = utcnow()
            log.info("%s (%s): %s", host.name, host.address, new_status)

        db.session.commit()


def _raise_alert(app, host, new_status):
    """Persist an alert row and optionally deliver it to a webhook."""
    if new_status == "offline":
        alert_type, message = "down", f"🔴 {host.name} ({host.address}) is DOWN"
    else:
        alert_type, message = "up", f"🟢 {host.name} ({host.address}) is back UP"

    db.session.add(Alert(host_id=host.id, alert_type=alert_type, message=message))
    log.warning(message)

    webhook_url = app.config.get("ALERT_WEBHOOK_URL")
    if webhook_url:
        try:
            # {"content": ...} is the Discord webhook format; Slack uses
            # {"text": ...} — adjust if you point this at Slack.
            requests.post(webhook_url, json={"content": message}, timeout=5)
        except requests.RequestException as exc:
            # Never let a broken webhook kill the monitoring loop.
            log.warning("Webhook delivery failed: %s", exc)


def run_forever(app):
    """Main worker loop: check all hosts, sleep, repeat."""
    interval = app.config["PING_INTERVAL_SECONDS"]
    log.info("Monitor started (interval: %ss)", interval)
    while True:
        try:
            check_all(app)
        except Exception:
            # One bad cycle (DB hiccup, etc.) must not crash the worker.
            log.exception("Monitoring cycle failed")
        time.sleep(interval)


def start_background_thread(app):
    """Run the monitor inside the current process (dev-server convenience).

    daemon=True means the thread dies with the main process instead of
    keeping it alive forever.
    """
    thread = threading.Thread(target=run_forever, args=(app,), daemon=True)
    thread.start()
    return thread


if __name__ == "__main__":
    # Entry point for the dedicated worker container: `python -m app.monitor`
    from . import create_app

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    run_forever(create_app())
