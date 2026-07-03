# syntax=docker/dockerfile:1
# "slim" = Debian with only the essentials -> smaller image, smaller attack surface.
FROM python:3.12-slim

# PYTHONDONTWRITEBYTECODE: no .pyc files inside the image (useless layers).
# PYTHONUNBUFFERED: logs go straight to stdout so `docker logs` shows them live.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# The app shells out to the `ping` binary, which slim images do not include.
# Update + install + clean the apt cache in ONE layer so the cache is not
# baked into the image.
RUN apt-get update \
    && apt-get install -y --no-install-recommends iputils-ping \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy ONLY requirements.txt first: Docker caches layers, so dependencies are
# reinstalled only when requirements.txt changes — not on every code edit.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Now the application code (changes often -> last layers).
COPY app/ ./app/
COPY run.py .

# Run as a non-root user: if the app is ever compromised, the attacker does
# not get root inside the container.
RUN useradd --create-home appuser && chown -R appuser:appuser /app
USER appuser

# Documents which port the app listens on (docker-compose does the publishing).
EXPOSE 5000

# Docker itself probes /health; `docker ps` then shows healthy/unhealthy.
# Uses Python's stdlib because slim images have no curl/wget.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:5000/health', timeout=2)" || exit 1

# gunicorn = production WSGI server. It imports the `app` object from run.py.
# The monitor thread is NOT started here (ENABLE_MONITOR_THREAD=0 in compose);
# the worker container runs `python -m app.monitor` instead.
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "--access-logfile", "-", "run:app"]
