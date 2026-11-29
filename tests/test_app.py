import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import checker, config, db, page, web
from tests.conftest import TEST_URL

SITE = {"name": "site", "url": "https://site.test"}
OK = (True, 200, 12, None)
FAIL = (False, 500, 30, "HTTP 500")


def client_for(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("status,up", [(200, True), (204, True), (404, False), (503, False)])
def test_check_status_codes(status, up):
    result = checker.check(SITE["url"], client_for(lambda r: httpx.Response(status)))
    assert result[0] is up and result[1] == status


def test_check_connection_error_is_down():
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)

    up, status, _, error = checker.check(SITE["url"], client_for(refuse))
    assert not up and status is None and "ConnectError" in error


@pytest.mark.parametrize("monitors", [
    [{"name": "a", "url": "ftp://x"}],
    [{"url": "https://x"}],
    [{"name": "a", "url": "https://x"}, {"name": "a", "url": "https://y"}],
])
def test_bad_monitor_files_are_rejected(tmp_path, monitors):
    path = tmp_path / "m.json"
    path.write_text(json.dumps(monitors))
    with pytest.raises(ValueError):
        config.load_monitors(str(path))


def run(conn, results):
    sent = []
    for r in results:
        checker.apply_result(conn, SITE, r, 3, notify=lambda subject, body: sent.append(subject))
    return sent


def test_two_failures_do_not_alert(conn):
    assert run(conn, [FAIL, FAIL, OK, FAIL, FAIL]) == []


def test_one_alert_per_incident_then_recovery(conn):
    assert run(conn, [FAIL] * 6 + [OK, OK]) == ["DOWN: site", "RECOVERED: site"]
    [incident] = db.recent_incidents(conn)
    assert incident["resolved_at"] is not None


def use_monitors(monkeypatch, tmp_path, monitors, url):
    path = tmp_path / "m.json"
    path.write_text(json.dumps(monitors))
    monkeypatch.setenv("MONITORS_FILE", str(path))
    monkeypatch.setenv("DATABASE_URL", url)


def test_endpoints(conn, monkeypatch, tmp_path):
    use_monitors(monkeypatch, tmp_path, [SITE, {"name": "<new>", "url": "https://new.test"}], TEST_URL)
    run(conn, [FAIL] * 3)

    with TestClient(web.app) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 200
        first, second = client.get("/api/status").json()
        assert first["state"] == "down" and first["incident_open"] and first["uptime_24h"] == 0
        assert second["state"] == "unknown"
        assert 'uptime_monitor_up{monitor="site"} 0.0' in client.get("/metrics").text
        page = client.get("/").text
        assert "ONGOING" in page and "&lt;new&gt;" in page and "<new>" not in page


def test_history_is_oldest_first_and_limited(conn):
    run(conn, [FAIL, OK, OK])
    assert [c["up"] for c in db.recent_checks(conn, "site", 2)] == [True, True]
    assert [c["up"] for c in db.recent_checks(conn, "site", 10)] == [False, True, True]


@pytest.mark.parametrize("states,expected", [
    (["up", "up"], "up"), (["up", "down", "stale"], "down"), (["up", "stale"], "stale"), ([], "unknown"),
])
def test_overall_banner_shows_the_worst_state(states, expected):
    assert page.overall([{"state": s} for s in states])[0] == expected


def test_old_result_shows_as_stale(conn):
    run(conn, [OK])
    conn.execute("UPDATE checks SET checked_at = now() - interval '2 days'")
    [item] = web.snapshot(conn, [SITE])
    assert item["state"] == "stale" and item["uptime_24h"] is None


def test_not_ready_without_database(monkeypatch, tmp_path):
    use_monitors(monkeypatch, tmp_path, [SITE], "postgresql://x:x@127.0.0.1:1/x")
    with TestClient(web.app) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 503
