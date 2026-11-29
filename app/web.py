"""Status page, JSON API, health checks and Prometheus metrics."""
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Response
from fastapi.responses import HTMLResponse, JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Gauge, generate_latest

from app import analyse, config, db
from app import page as status_page

HISTORY_SLOTS = 60
analyse_limit = analyse.RateLimit()


def snapshot(conn, monitors) -> list[dict]:
    """Current state of each monitor. A result older than three intervals means the checker has stopped."""
    stale_after = 3 * config.check_interval()
    items = []
    for m in monitors:
        row = db.latest_status(conn, m["name"])
        state = "unknown"
        if row:
            age = (datetime.now(timezone.utc) - row["checked_at"]).total_seconds()
            state = "stale" if age > stale_after else ("up" if row["up"] else "down")
        items.append({
            "name": m["name"],
            "url": m["url"],
            "state": state,
            "latency_ms": row["latency_ms"] if row else None,
            "uptime_24h": float(row["uptime_24h"]) if row and row["uptime_24h"] is not None else None,
            "incident_open": row["incident_open"] if row else False,
            "checked_at": row["checked_at"].isoformat() if row else None,
        })
    return items


def render_metrics(items) -> bytes:
    registry = CollectorRegistry()

    def gauge(name, help_text):
        return Gauge(name, help_text, ["monitor"], registry=registry)

    up = gauge("uptime_monitor_up", "1 if the last check succeeded and is recent")
    latency = gauge("uptime_monitor_latency_seconds", "Duration of the last check")
    last = gauge("uptime_monitor_last_check_timestamp_seconds", "When the last check ran")
    incident = gauge("uptime_monitor_incident_open", "1 while an incident is open")
    for i in items:
        if i["checked_at"] is None:
            continue
        up.labels(i["name"]).set(1 if i["state"] == "up" else 0)
        latency.labels(i["name"]).set(i["latency_ms"] / 1000)
        last.labels(i["name"]).set(datetime.fromisoformat(i["checked_at"]).timestamp())
        incident.labels(i["name"]).set(1 if i["incident_open"] else 0)
    return generate_latest(registry)


def incidents_for(conn, monitors) -> list[dict]:
    """Incidents of sites still monitored; history of removed sites stays in the database."""
    return db.recent_incidents(conn, [m["name"] for m in monitors])


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.monitors = config.load_monitors()
    app.state.db_url = config.database_url()
    app.state.schema_ready = False
    yield


app = FastAPI(title="uptime-monitor", lifespan=lifespan)


def connection():
    conn = db.connect(app.state.db_url)
    if not app.state.schema_ready:
        db.init_schema(conn)
        app.state.schema_ready = True
    return conn


@app.get("/healthz")
def healthz():
    """Liveness: the process runs. No database call, so a database outage does not restart the app."""
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    """Readiness: only send traffic here if the database answers."""
    try:
        with connection() as conn:
            conn.execute("SELECT 1")
    except Exception:
        return JSONResponse({"status": "database unavailable"}, status_code=503)
    return {"status": "ready"}


@app.get("/api/status")
def api_status():
    with connection() as conn:
        return snapshot(conn, app.state.monitors)


@app.get("/metrics")
def metrics():
    with connection() as conn:
        items = snapshot(conn, app.state.monitors)
    return Response(render_metrics(items), media_type=CONTENT_TYPE_LATEST)


@app.get("/", response_class=HTMLResponse)
def page():
    with connection() as conn:
        monitors = app.state.monitors
        histories = {m["name"]: db.recent_checks(conn, m["name"], HISTORY_SLOTS) for m in monitors}
        return status_page.render(snapshot(conn, monitors), histories, incidents_for(conn, monitors), HISTORY_SLOTS)


@app.get("/analyse", response_class=HTMLResponse)
def analyse_page(url: str = ""):
    """Needs no database, so it works during a database outage."""
    if not analyse_limit.allow():
        return HTMLResponse(status_page.render_analysis(url, error="Too many requests. Try again in a minute."), 429)
    try:
        return status_page.render_analysis(url, result=analyse.analyse(url))
    except analyse.AnalysisError as e:
        return HTMLResponse(status_page.render_analysis(url, error=str(e)), 400)
