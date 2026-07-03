"""Entry point.

* Local development:  python run.py
    -> Flask dev server + monitor thread in one process (zero setup).
* Production (Docker): gunicorn "run:app"
    -> gunicorn imports the `app` object below; the monitor runs as a
       SEPARATE container (see docker-compose.yml), so ENABLE_MONITOR_THREAD
       is set to 0 there to avoid duplicate pings from each gunicorn worker.
"""
import os

from app import create_app
from app.monitor import start_background_thread

app = create_app()

if os.environ.get("ENABLE_MONITOR_THREAD", "1") == "1":
    start_background_thread(app)

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG", "1") == "1",
    )
