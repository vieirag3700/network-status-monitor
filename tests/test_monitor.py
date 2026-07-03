"""Tests for the monitoring worker (monitor.py).

We never ping real hosts in tests: subprocess/ping is replaced with fakes so
tests are deterministic and run anywhere (including CI runners with no ICMP).
"""
import subprocess

from app import monitor
from app.models import Alert, Host, PingResult, db


# ---------------------------------------------------------------- ping_host

def fake_run(returncode, stdout=""):
    """Build a replacement for subprocess.run returning a canned result."""
    def _run(*args, **kwargs):
        return subprocess.CompletedProcess(args, returncode, stdout=stdout)
    return _run


def test_ping_host_online_parses_latency(monkeypatch):
    output = "64 bytes from 8.8.8.8: icmp_seq=1 ttl=115 time=13.4 ms"
    monkeypatch.setattr(monitor.subprocess, "run", fake_run(0, output))
    assert monitor.ping_host("8.8.8.8") == (True, 13.4)


def test_ping_host_parses_windows_portuguese_output(monkeypatch):
    output = "Resposta de 8.8.8.8: bytes=32 tempo=13ms TTL=115"
    monkeypatch.setattr(monitor.subprocess, "run", fake_run(0, output))
    assert monitor.ping_host("8.8.8.8") == (True, 13.0)


def test_ping_host_offline_on_nonzero_exit(monkeypatch):
    monkeypatch.setattr(monitor.subprocess, "run", fake_run(1))
    assert monitor.ping_host("10.255.255.1") == (False, None)


def test_ping_host_offline_on_timeout(monkeypatch):
    def _timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="ping", timeout=2)
    monkeypatch.setattr(monitor.subprocess, "run", _timeout)
    assert monitor.ping_host("10.255.255.1") == (False, None)


# ---------------------------------------------------------------- check_all

def seed_host(app):
    with app.app_context():
        host = Host(name="Router", address="192.168.1.1")
        db.session.add(host)
        db.session.commit()
        return host.id


def set_ping(monkeypatch, is_online, latency=10.0):
    monkeypatch.setattr(
        monitor, "ping_host",
        lambda address, timeout=2: (is_online, latency if is_online else None),
    )


def test_check_all_records_history_and_status(app, monkeypatch):
    host_id = seed_host(app)
    set_ping(monkeypatch, True)

    monitor.check_all(app)

    with app.app_context():
        host = db.session.get(Host, host_id)
        assert host.status == "online"
        assert host.last_checked is not None
        results = PingResult.query.filter_by(host_id=host_id).all()
        assert len(results) == 1
        assert results[0].is_online is True
        assert results[0].latency_ms == 10.0


def test_first_check_never_alerts(app, monkeypatch):
    seed_host(app)
    set_ping(monkeypatch, False)  # host is down on the very first check

    monitor.check_all(app)

    with app.app_context():
        # unknown -> offline is not a transition worth alerting about
        assert Alert.query.count() == 0


def test_alert_on_down_and_recovery(app, monkeypatch):
    seed_host(app)

    set_ping(monkeypatch, True)
    monitor.check_all(app)   # unknown -> online (no alert)

    set_ping(monkeypatch, False)
    monitor.check_all(app)   # online -> offline (DOWN alert)

    set_ping(monkeypatch, True)
    monitor.check_all(app)   # offline -> online (UP alert)

    with app.app_context():
        alerts = Alert.query.order_by(Alert.created_at).all()
        assert [a.alert_type for a in alerts] == ["down", "up"]
        assert "DOWN" in alerts[0].message
        assert "back UP" in alerts[1].message


def test_disabled_hosts_are_skipped(app, monkeypatch):
    with app.app_context():
        db.session.add(Host(name="Off", address="10.0.0.1", enabled=False))
        db.session.commit()
    set_ping(monkeypatch, True)

    monitor.check_all(app)

    with app.app_context():
        assert PingResult.query.count() == 0
