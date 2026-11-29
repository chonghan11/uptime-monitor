"""All SQL lives here."""
import psycopg
from psycopg.rows import dict_row

SCHEMA = """
CREATE TABLE IF NOT EXISTS checks (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    monitor     text        NOT NULL,
    checked_at  timestamptz NOT NULL DEFAULT now(),
    up          boolean     NOT NULL,
    status_code integer,
    latency_ms  integer     NOT NULL,
    error       text
);
CREATE INDEX IF NOT EXISTS checks_monitor_id ON checks (monitor, id DESC);

CREATE TABLE IF NOT EXISTS incidents (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    monitor     text        NOT NULL,
    started_at  timestamptz NOT NULL DEFAULT now(),
    resolved_at timestamptz,
    cause       text        NOT NULL
);
-- The database itself guarantees at most one open incident per monitor.
CREATE UNIQUE INDEX IF NOT EXISTS one_open_incident ON incidents (monitor) WHERE resolved_at IS NULL;
"""


def connect(url: str) -> psycopg.Connection:
    return psycopg.connect(url, autocommit=True, row_factory=dict_row, connect_timeout=5)


def init_schema(conn) -> None:
    # The web and checker processes start together; the lock stops them creating tables at the same moment.
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(727001)")
        conn.execute(SCHEMA)


def record_check(conn, monitor, up, status_code, latency_ms, error) -> None:
    conn.execute(
        "INSERT INTO checks (monitor, up, status_code, latency_ms, error) VALUES (%s, %s, %s, %s, %s)",
        (monitor, up, status_code, latency_ms, error),
    )


def recent_results(conn, monitor, limit) -> list[bool]:
    rows = conn.execute(
        "SELECT up FROM checks WHERE monitor = %s ORDER BY id DESC LIMIT %s", (monitor, limit)
    ).fetchall()
    return [r["up"] for r in rows]


def recent_checks(conn, monitor, limit) -> list[dict]:
    """The newest `limit` checks, returned oldest first for drawing left to right."""
    rows = conn.execute(
        "SELECT up, latency_ms, checked_at FROM checks WHERE monitor = %s ORDER BY id DESC LIMIT %s", (monitor, limit)
    ).fetchall()
    return rows[::-1]


def open_incident(conn, monitor, cause) -> bool:
    """Returns True only if a new incident was created."""
    row = conn.execute(
        "INSERT INTO incidents (monitor, cause) VALUES (%s, %s) "
        "ON CONFLICT (monitor) WHERE resolved_at IS NULL DO NOTHING RETURNING id",
        (monitor, cause),
    ).fetchone()
    return row is not None


def resolve_incident(conn, monitor) -> bool:
    """Returns True only if there was an open incident to close."""
    row = conn.execute(
        "UPDATE incidents SET resolved_at = now() WHERE monitor = %s AND resolved_at IS NULL RETURNING id",
        (monitor,),
    ).fetchone()
    return row is not None


def latest_status(conn, monitor) -> dict | None:
    return conn.execute(
        """
        SELECT up, latency_ms, checked_at,
               (SELECT round(100.0 * count(*) FILTER (WHERE up) / NULLIF(count(*), 0), 2)
                  FROM checks WHERE monitor = %(m)s AND checked_at > now() - interval '24 hours') AS uptime_24h,
               EXISTS (SELECT 1 FROM incidents WHERE monitor = %(m)s AND resolved_at IS NULL) AS incident_open
          FROM checks WHERE monitor = %(m)s ORDER BY id DESC LIMIT 1
        """,
        {"m": monitor},
    ).fetchone()


def recent_incidents(conn, monitors=None, limit=10) -> list[dict]:
    """`monitors` limits the result to those names; None means all."""
    return conn.execute(
        "SELECT monitor, started_at, resolved_at, cause FROM incidents "
        "WHERE %(names)s::text[] IS NULL OR monitor = ANY(%(names)s) ORDER BY id DESC LIMIT %(limit)s",
        {"names": monitors, "limit": limit},
    ).fetchall()


def delete_old_checks(conn, days=30) -> None:
    conn.execute("DELETE FROM checks WHERE checked_at < now() - make_interval(days => %s)", (days,))
