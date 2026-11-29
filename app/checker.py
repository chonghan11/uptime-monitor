"""The background worker: check every site, store the result, open or close incidents."""
import logging
import signal
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from app import alerts, config, db

log = logging.getLogger("checker")


def check(url: str, client: httpx.Client) -> tuple[bool, int | None, int, str | None]:
    """Returns (up, status_code, latency_ms, error). Up means a final status below 400."""
    start = time.perf_counter()
    status, error = None, None
    try:
        # stream() reads only the status line and headers, so a huge page costs nothing.
        with client.stream("GET", url) as response:
            status = response.status_code
        if status >= 400:
            error = f"HTTP {status}"
    except httpx.HTTPError as e:
        error = f"{type(e).__name__}: {e}"[:300]
    latency_ms = int((time.perf_counter() - start) * 1000)
    return error is None, status, latency_ms, error


def apply_result(conn, monitor: dict, result, threshold: int, notify=alerts.send) -> None:
    """Open an incident after `threshold` failures in a row; close it on the first success."""
    up, status, latency_ms, error = result
    name = monitor["name"]
    db.record_check(conn, name, up, status, latency_ms, error)
    if up:
        if db.resolve_incident(conn, name):
            notify(f"RECOVERED: {name}", f"{monitor['url']} is responding again.")
        return
    recent = db.recent_results(conn, name, threshold)
    if len(recent) == threshold and not any(recent) and db.open_incident(conn, name, error):
        notify(f"DOWN: {name}", f"{monitor['url']} failed {threshold} checks in a row. Last error: {error}")


def run_once(conn, monitors, client, threshold) -> None:
    # Network calls run in parallel; database writes stay on this one thread.
    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(lambda m: check(m["url"], client), monitors))
    for monitor, result in zip(monitors, results):
        apply_result(conn, monitor, result, threshold)
        log.info("%s up=%s status=%s latency_ms=%s", monitor["name"], result[0], result[1], result[2])


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    monitors = config.load_monitors()
    url, interval, threshold = config.database_url(), config.check_interval(), config.fail_threshold()

    # Docker and Kubernetes stop containers with SIGTERM, so finish the current round and exit cleanly.
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())

    with httpx.Client(timeout=10, follow_redirects=True, headers={"User-Agent": "uptime-monitor"}) as client:
        while not stop.is_set():
            started = time.monotonic()
            try:
                with db.connect(url) as conn:
                    db.init_schema(conn)
                    run_once(conn, monitors, client, threshold)
                    db.delete_old_checks(conn)
            except Exception:
                log.exception("check round failed; will retry")
            stop.wait(max(0, interval - (time.monotonic() - started)))


if __name__ == "__main__":
    main()
