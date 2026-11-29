"""Settings come from environment variables, so the same code runs on a laptop, in Docker and in Kubernetes."""
import json
import os


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set (see .env.example)")
    return url


def check_interval() -> int:
    return int(os.environ.get("CHECK_INTERVAL_SECONDS", "60"))


def fail_threshold() -> int:
    return int(os.environ.get("FAIL_THRESHOLD", "3"))


def load_monitors(path: str | None = None) -> list[dict]:
    """The sites live in a file, not behind a public API, so strangers cannot make us call arbitrary URLs."""
    path = path or os.environ.get("MONITORS_FILE", "monitors.json")
    with open(path, encoding="utf-8") as f:
        monitors = json.load(f)
    names = set()
    for m in monitors:
        if not m.get("name") or not str(m.get("url", "")).startswith(("http://", "https://")):
            raise ValueError(f"each monitor needs a name and an http(s) url: {m}")
        if m["name"] in names:
            raise ValueError(f"duplicate monitor name: {m['name']}")
        names.add(m["name"])
    return monitors
