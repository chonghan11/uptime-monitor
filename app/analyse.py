"""One-off analysis of a website a visitor types in.

Because strangers choose the address, this guards against SSRF (making our server call internal systems):
only http/https on ports 80 and 443, every address must be public, every redirect is checked again,
and we connect to the exact address we checked so DNS cannot be switched in between.
"""
import ipaddress
import socket
import threading
import time
from collections import deque
from datetime import datetime, timezone

import httpx

MAX_REDIRECTS = 5
TIMEOUT = 8
SECURITY_HEADERS = {
    "strict-transport-security": "Forces browsers to use HTTPS",
    "content-security-policy": "Limits what the page may load",
    "x-content-type-options": "Stops file type guessing",
    "x-frame-options": "Stops other sites framing the page",
    "referrer-policy": "Controls what is shared with other sites",
}


class AnalysisError(ValueError):
    """A message that is safe to show to the visitor."""


class RateLimit:
    """At most `limit` analyses per `window` seconds for the whole server."""

    def __init__(self, limit=20, window=60):
        self.limit, self.window = limit, window
        self.calls: deque[float] = deque()
        self.lock = threading.Lock()

    def allow(self) -> bool:
        now = time.monotonic()
        with self.lock:
            while self.calls and now - self.calls[0] > self.window:
                self.calls.popleft()
            if len(self.calls) >= self.limit:
                return False
            self.calls.append(now)
            return True


def normalise(text: str) -> httpx.URL:
    text = text.strip()
    if not text or len(text) > 500 or any(c.isspace() for c in text):
        raise AnalysisError("Enter a website address, for example github.com")
    if "://" not in text:
        text = "https://" + text
    try:
        url = httpx.URL(text)
        port = url.port
    except (httpx.InvalidURL, ValueError):
        raise AnalysisError("That is not a valid website address")
    if url.scheme not in ("http", "https") or not url.host:
        raise AnalysisError("Only http and https websites can be analysed")
    if url.userinfo or port not in (None, 80, 443):
        raise AnalysisError("Addresses with a password or a custom port are not allowed")
    return url


def public_address(host: str, resolve=socket.getaddrinfo) -> str:
    try:
        found = [info[4][0] for info in resolve(host, None, type=socket.SOCK_STREAM)]
    except (OSError, UnicodeError):
        raise AnalysisError(f"Could not find a website called {host}")
    for address in found:
        ip = ipaddress.ip_address(address.split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            raise AnalysisError("That address is private or internal, so it cannot be analysed")
    if not found:
        raise AnalysisError(f"Could not find a website called {host}")
    return next((a for a in found if ":" not in a), found[0])  # IPv4 first: containers often lack IPv6


def certificate_days(response) -> int | None:
    stream = response.extensions.get("network_stream")
    tls = stream.get_extra_info("ssl_object") if stream else None
    cert = tls.getpeercert() if tls else None
    if not cert or "notAfter" not in cert:
        return None
    expires = datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
    return (expires - datetime.now(timezone.utc)).days


def analyse(text: str, transport=None, resolve=socket.getaddrinfo) -> dict:
    url = normalise(text)
    redirects = []
    started = time.perf_counter()
    # trust_env=False: a proxy setting must not send the request somewhere we did not check.
    with httpx.Client(timeout=TIMEOUT, transport=transport, trust_env=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            address = public_address(url.host, resolve)
            host_header = url.netloc.decode("ascii")
            request = client.build_request(
                "GET", url.copy_with(host=address),
                headers={"Host": host_header, "User-Agent": "uptime-monitor"},
                extensions={"sni_hostname": url.raw_host.decode("ascii")},
            )
            try:
                response = client.send(request, stream=True)  # headers only; the body is never downloaded
            except httpx.TimeoutException:
                raise AnalysisError(f"{url.host} did not answer within {TIMEOUT} seconds")
            except httpx.HTTPError as e:
                if "CERTIFICATE_VERIFY_FAILED" in str(e):
                    raise AnalysisError(f"{url.host} has an invalid or expired HTTPS certificate")
                raise AnalysisError(f"Could not connect to {url.host}")
            try:
                location = response.headers.get("location")
                if response.is_redirect and location:
                    redirects.append(str(url))
                    url = normalise(str(url.join(location)))
                    continue
                return {
                    "url": str(url),
                    "status": response.status_code,
                    "up": response.status_code < 400,
                    "response_ms": int((time.perf_counter() - started) * 1000),
                    "address": address,
                    "https": url.scheme == "https",
                    "certificate_days": certificate_days(response),
                    "redirects": redirects,
                    "server": response.headers.get("server", "not stated")[:80],
                    "headers": [(name, why, name in response.headers) for name, why in SECURITY_HEADERS.items()],
                }
            finally:
                response.close()
    raise AnalysisError("Too many redirects")
