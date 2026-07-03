# 📡 Network Status Monitor

[![CI/CD](https://github.com/vieirag3700/network-status-monitor/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/vieirag3700/network-status-monitor/actions/workflows/ci-cd.yml)
![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.0-black?logo=flask)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)

A self-hosted network monitoring dashboard that pings a configurable list of hosts,
shows their status in (near) real time, keeps a latency/availability history and
raises alerts when a host goes down or recovers — optionally delivered to a
Discord webhook.

Built as a hands-on **DevOps learning project**: the application is intentionally
simple so the focus stays on containerization, orchestration and the CI/CD
pipeline around it.

> 🇵🇹 A study guide explaining every file of this project line by line (in
> Portuguese) lives in [`docs/GUIA-DE-ESTUDO.md`](docs/GUIA-DE-ESTUDO.md).

## ✨ Features

- **Live dashboard** — online/offline status, latency and last-check time per host
- **Configurable host list** — add/remove hosts from the web UI, persisted in the DB
- **History** — every ping result is stored and exposed via a JSON API
- **Alerts** — state transitions (up → down, down → up) are recorded and can be
  pushed to a Discord/Slack webhook
- **Health endpoint** — `/health` verifies app + database, used by the Docker
  `HEALTHCHECK` and the CI smoke test

## 🏗️ Architecture

```mermaid
flowchart LR
    subgraph Docker Compose
        WEB["🌐 web<br/>Flask + gunicorn<br/>:5000"]
        MON["🔁 monitor<br/>worker process<br/>(same image)"]
        DB[("🗄️ db<br/>PostgreSQL 16")]
    end

    USER["👤 Browser<br/>dashboard + JSON API"] -->|HTTP :5000| WEB
    WEB -->|read hosts / history / alerts| DB
    MON -->|write results + alerts| DB
    MON -->|ICMP ping every 30s| NET["🌍 Monitored hosts<br/>8.8.8.8, 1.1.1.1, gateway, ..."]
    MON -.->|on state change| HOOK["💬 Discord webhook<br/>(optional)"]
```

Two containers share **one image** but play different roles: `web` serves the
dashboard/API with gunicorn, while `monitor` runs the ping loop as a dedicated
worker — so scaling the web tier never duplicates the monitoring.

### CI/CD pipeline

```mermaid
flowchart LR
    PUSH["git push /<br/>pull request"] --> LINT["🔍 Lint<br/>flake8"]
    LINT --> TEST["🧪 Tests<br/>pytest + coverage"]
    TEST --> BUILD["🐳 Build image<br/>+ smoke test /health"]
    BUILD -->|main only| PUB["📦 Push to GHCR<br/>:latest + :sha"]
    PUB -->|main + DEPLOY_ENABLED| DEP["🚀 Deploy<br/>SSH → docker compose up -d"]
```

Every stage gates the next one. Pull requests stop after the smoke test;
only reviewed code on `main` is published to the registry and deployed.

## 🚀 Quick start (Docker)

```bash
git clone https://github.com/vieirag3700/network-status-monitor.git
cd network-status-monitor
cp .env.example .env        # optional: customise ports/passwords/webhook
docker compose up --build
```

Open **http://localhost:5000** — the dashboard starts monitoring Google DNS and
Cloudflare DNS out of the box; add your own hosts from the UI.

## 💻 Local development (no Docker)

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt -r requirements-dev.txt
python run.py                     # SQLite + monitor thread, http://localhost:5000
```

### Running tests

```bash
pytest --cov=app        # unit tests + coverage
flake8 app tests run.py # lint
```

## 🔌 API

| Method | Endpoint                      | Description                        |
|--------|-------------------------------|------------------------------------|
| GET    | `/health`                     | App + database health check        |
| GET    | `/api/hosts`                  | List hosts with current status     |
| POST   | `/api/hosts`                  | Add host `{"name", "address"}`     |
| DELETE | `/api/hosts/<id>`             | Remove host (and its history)      |
| GET    | `/api/hosts/<id>/history`     | Ping history (`?limit=50`)         |
| GET    | `/api/alerts`                 | Recent up/down alerts              |

## ⚙️ Configuration

All settings are environment variables (12-factor style) — see
[`.env.example`](.env.example):

| Variable                | Default                  | Purpose                        |
|-------------------------|--------------------------|--------------------------------|
| `DATABASE_URL`          | `sqlite:///monitor.db`   | SQLAlchemy connection string   |
| `PING_INTERVAL_SECONDS` | `30`                     | Seconds between check cycles   |
| `PING_TIMEOUT_SECONDS`  | `2`                      | Per-ping timeout               |
| `DEFAULT_HOSTS`         | Google + Cloudflare DNS  | Seeded into an empty database  |
| `ALERT_WEBHOOK_URL`     | *(empty = disabled)*     | Discord webhook for alerts     |

## 📸 Screenshots

<!-- After running the app, add screenshots to docs/screenshots/ and update: -->
<!-- ![Dashboard](docs/screenshots/dashboard.png) -->
*Coming soon — run `docker compose up` and see it live!*

## 📁 Project structure

```
├── app/
│   ├── __init__.py        # App factory + DB seeding
│   ├── config.py          # Env-var based configuration
│   ├── models.py          # Host / PingResult / Alert (SQLAlchemy)
│   ├── monitor.py         # Ping worker (also runs standalone)
│   ├── routes.py          # Dashboard, /health and JSON API
│   ├── templates/         # index.html
│   └── static/            # style.css, app.js
├── tests/                 # pytest unit tests (no real pings)
├── .github/workflows/     # ci-cd.yml — the pipeline
├── Dockerfile             # Non-root, healthcheck, gunicorn
├── docker-compose.yml     # web + monitor + PostgreSQL
└── docs/GUIA-DE-ESTUDO.md # Line-by-line study guide (PT)
```

## 🎓 What I learned

Coming from a **networking background** (Cisco, FortiGate, Hyper-V), this project
was my bridge into DevOps:

- **Containerization** — writing a Dockerfile with layer-cache-friendly ordering,
  a non-root user, a `HEALTHCHECK`, and understanding why images should be small
  and reproducible (pinned dependencies).
- **Orchestration with Docker Compose** — multi-service stacks, named volumes for
  persistence, service DNS (`db` resolves inside the network), healthcheck-gated
  startup ordering, and the "one image, many roles" pattern (web vs. worker).
- **CI/CD with GitHub Actions** — a staged pipeline (lint → test → build → publish
  → deploy) where each stage gates the next, Docker layer caching in CI, publishing
  to GitHub Container Registry with the built-in `GITHUB_TOKEN`, and gating deploys
  with environments/variables.
- **Testing for automation** — dependency injection via the app factory, in-memory
  databases, and mocking `subprocess` so tests never depend on a real network.
- **12-factor configuration** — the same artifact runs on my laptop (SQLite), in
  Compose (PostgreSQL) and in CI, configured purely by environment variables.
- **Networking knowledge applied** — ICMP behaviour, timeouts vs. unreachable
  responses, and why the ping binary needs `CAP_NET_RAW` inside a container.

## 📄 License

[MIT](LICENSE)
