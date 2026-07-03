"""Tests for the HTTP API (routes.py)."""


def add_host(client, name="Router", address="192.168.1.1"):
    return client.post("/api/hosts", json={"name": name, "address": address})


def test_health_ok(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok", "database": "connected"}


def test_hosts_empty_initially(client):
    assert client.get("/api/hosts").get_json() == []


def test_add_host(client):
    resp = add_host(client)
    assert resp.status_code == 201
    data = resp.get_json()
    assert data["name"] == "Router"
    assert data["address"] == "192.168.1.1"
    assert data["status"] == "unknown"  # never checked yet

    hosts = client.get("/api/hosts").get_json()
    assert len(hosts) == 1


def test_add_host_requires_name_and_address(client):
    assert client.post("/api/hosts", json={"name": "x"}).status_code == 400
    assert client.post("/api/hosts", json={"address": "1.1.1.1"}).status_code == 400
    assert client.post("/api/hosts", json={}).status_code == 400


def test_add_duplicate_address_rejected(client):
    add_host(client)
    resp = add_host(client, name="Copy")
    assert resp.status_code == 409


def test_delete_host(client):
    host_id = add_host(client).get_json()["id"]
    assert client.delete(f"/api/hosts/{host_id}").status_code == 200
    assert client.get("/api/hosts").get_json() == []


def test_delete_missing_host_returns_404(client):
    assert client.delete("/api/hosts/999").status_code == 404


def test_history_for_new_host_is_empty(client):
    host_id = add_host(client).get_json()["id"]
    resp = client.get(f"/api/hosts/{host_id}/history")
    assert resp.status_code == 200
    assert resp.get_json()["history"] == []


def test_alerts_empty_initially(client):
    assert client.get("/api/alerts").get_json() == []


def test_default_hosts_are_seeded():
    from app import create_app

    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "DEFAULT_HOSTS": "Google DNS=8.8.8.8,1.1.1.1",
    })
    hosts = app.test_client().get("/api/hosts").get_json()
    assert {h["address"] for h in hosts} == {"8.8.8.8", "1.1.1.1"}
    # Entry without "=" uses the address as its name too.
    assert {h["name"] for h in hosts} == {"Google DNS", "1.1.1.1"}
