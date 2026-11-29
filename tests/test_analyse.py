import httpx
import pytest
from fastapi.testclient import TestClient

from app import analyse, web

PUBLIC = "93.184.216.34"


def resolver(table):
    def resolve(host, port, **kwargs):
        if host not in table:
            raise OSError("unknown host")
        return [(None, None, None, "", (table[host], 0))]

    return resolve


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.5", "192.168.1.1", "172.16.0.1", "169.254.169.254", "0.0.0.0", "::1", "fd00::1",
    "::ffff:127.0.0.1", "100.64.0.1", "224.0.0.1",
])
def test_internal_addresses_are_refused(address):
    with pytest.raises(analyse.AnalysisError, match="private or internal"):
        analyse.analyse("http://sneaky.test", resolve=resolver({"sneaky.test": address}))


@pytest.mark.parametrize("text", [
    "", "file:///etc/passwd", "ftp://site.test", "http://site.test:5432", "http://user:pw@site.test", "two words",
])
def test_bad_input_is_refused(text):
    with pytest.raises(analyse.AnalysisError):
        analyse.normalise(text)


def test_redirect_to_internal_address_is_refused():
    transport = httpx.MockTransport(lambda r: httpx.Response(302, headers={"location": "http://meta.test/"}))
    with pytest.raises(analyse.AnalysisError, match="private or internal"):
        analyse.analyse("site.test", transport, resolver({"site.test": PUBLIC, "meta.test": "169.254.169.254"}))


def test_result_connects_to_the_checked_address():
    seen = []

    def handler(request):
        seen.append((request.url.host, request.headers["host"], request.extensions["sni_hostname"]))
        return httpx.Response(200, headers={"x-frame-options": "DENY"})

    result = analyse.analyse("site.test", httpx.MockTransport(handler), resolver({"site.test": PUBLIC}))
    assert seen == [(PUBLIC, "site.test", "site.test")]
    assert result["up"] and result["https"] and result["url"] == "https://site.test"
    assert sum(found for _, _, found in result["headers"]) == 1


def test_redirect_loop_stops():
    transport = httpx.MockTransport(lambda r: httpx.Response(301, headers={"location": "/again"}))
    with pytest.raises(analyse.AnalysisError, match="Too many redirects"):
        analyse.analyse("site.test", transport, resolver({"site.test": PUBLIC}))


def test_page_escapes_input_and_limits_requests(monkeypatch, tmp_path):
    path = tmp_path / "m.json"
    path.write_text("[]")
    monkeypatch.setenv("MONITORS_FILE", str(path))
    monkeypatch.setenv("DATABASE_URL", "postgresql://x:x@127.0.0.1:1/x")
    monkeypatch.setattr(web, "analyse_limit", analyse.RateLimit(limit=1))
    with TestClient(web.app) as client:
        first = client.get("/analyse", params={"url": "<script>alert(1)</script>"})
        assert first.status_code == 400 and "<script>alert" not in first.text
        assert client.get("/analyse", params={"url": "site.test"}).status_code == 429
