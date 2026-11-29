"""The HTML status page. Server-rendered with no external files, so it works even when much else is broken."""
from datetime import datetime, timezone
from html import escape

# Every state has an icon and a word, so meaning never depends on colour alone.
STATES = {
    "up": ("&#10003;", "Operational"),
    "down": ("&#10005;", "Down"),
    "stale": ("!", "No recent data"),
    "unknown": ("?", "Waiting"),
}

STYLE = """
:root{color-scheme:light dark;--page:#f9f9f7;--card:#fcfcfb;--ink:#0b0b0b;--muted:#5f5e5a;--line:#e4e3de;
--good:#0ca30c;--bad:#d03b3b;--warn:#fab219;--series:#2a78d6}
@media (prefers-color-scheme:dark){:root{--page:#0d0d0d;--card:#1a1a19;--ink:#fff;--muted:#c3c2b7;--line:#32322f;--series:#3987e5}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:820px;margin:0 auto;padding:2.5rem 1rem 3rem}
h1{font-size:1.5rem;margin:0}h2{font-size:1rem;margin:2rem 0 .75rem}h3{font-size:1.05rem;margin:0}
a{color:var(--muted);overflow-wrap:anywhere}
.sub,.meta,footer{color:var(--muted);font-size:.85rem}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:1rem 1.25rem;margin-bottom:.75rem}
.banner{display:flex;gap:.75rem;align-items:center;margin-top:1.25rem;font-size:1.15rem;font-weight:600;border-left:6px solid var(--tone)}
.up{--tone:var(--good)}.down{--tone:var(--bad)}.stale,.unknown{--tone:var(--warn)}
.icon{display:inline-grid;place-items:center;width:1.35rem;height:1.35rem;border-radius:50%;background:var(--tone);color:#fff;font-size:.8rem;font-weight:700;flex:none}
.stale .icon,.unknown .icon{color:#0b0b0b}
.tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:.75rem;margin-top:.75rem}
.tiles .card{margin:0}.tiles b{display:block;font-size:1.6rem}
.head{display:flex;justify-content:space-between;gap:1rem;align-items:flex-start;flex-wrap:wrap}
.pill{display:inline-flex;gap:.4rem;align-items:center;font-weight:600;white-space:nowrap}
.bars{display:flex;gap:2px;height:32px;margin:.9rem 0 .25rem}
.bars i{flex:1;border-radius:2px;background:var(--line)}
.bars i.ok{background:var(--good)}.bars i.fail{background:var(--bad)}
.bars i:hover{opacity:.6}
.range{display:flex;justify-content:space-between;flex-wrap:wrap;gap:0 .75rem}.range span{white-space:nowrap}
.spark{display:block;width:100%;height:44px;margin-top:.75rem}
.spark polyline{fill:none;stroke:var(--series);stroke-width:2;vector-effect:non-scaling-stroke;stroke-linejoin:round}
.incident{display:flex;gap:.75rem;align-items:flex-start}
.incident p{margin:0;overflow-wrap:anywhere}
footer{margin-top:2rem}
.search{display:flex;gap:.5rem;margin-top:1.25rem}
.search input{flex:1;min-width:0;font:inherit;padding:.65rem .9rem;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--ink)}
.search button{font:inherit;font-weight:600;padding:.65rem 1.1rem;border:0;border-radius:10px;background:var(--series);color:#fff;cursor:pointer}
.checks{list-style:none;padding:0;margin:0}.checks li{display:flex;gap:.75rem;padding:.5rem 0;border-bottom:1px solid var(--line)}
.checks li:last-child{border:0}
dl{display:grid;grid-template-columns:auto 1fr;gap:.35rem 1rem;margin:0}dt{color:var(--muted)}dd{margin:0;overflow-wrap:anywhere}
@media (max-width:520px){.tiles{gap:.5rem}.tiles .card{padding:.6rem}.tiles b{font-size:1.15rem}.bars{gap:1px}}
"""


def utc(moment: datetime) -> str:
    return f"{moment.astimezone(timezone.utc):%d %b %H:%M} UTC"


def duration(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} s"
    hours, minutes = divmod(seconds // 60, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min"


def overall(items) -> tuple[str, str]:
    states = [i["state"] for i in items]
    down = states.count("down")
    if down:
        return "down", f"{down} of {len(states)} sites down"
    if "stale" in states:
        return "stale", "Monitoring data is out of date"
    if "unknown" in states or not states:
        return "unknown", "Waiting for the first checks"
    return "up", "All systems operational"


def history_bars(checks, slots) -> str:
    """One bar per check, oldest on the left; grey bars are slots with no data yet."""
    bars = ["<i></i>"] * (slots - len(checks))
    for c in checks:
        result = "passed" if c["up"] else "failed"
        bars.append(f"<i class='{'ok' if c['up'] else 'fail'}' title='{utc(c['checked_at'])}: {result}, {c['latency_ms']} ms'></i>")
    passed = sum(c["up"] for c in checks)
    return f"<div class='bars' role='img' aria-label='{passed} of {len(checks)} recent checks passed'>{''.join(bars)}</div>"


def sparkline(checks) -> str:
    values = [c["latency_ms"] for c in checks]
    if len(values) < 2:
        return ""
    top = max(max(values), 1)
    points = " ".join(f"{n * 600 / (len(values) - 1):.1f},{40 - v / top * 36:.1f}" for n, v in enumerate(values))
    return (
        "<svg class='spark' viewBox='0 0 600 44' preserveAspectRatio='none' role='img' aria-label='Response time'>"
        f"<title>Response time, 0 to {top} ms</title><polyline points='{points}'/></svg>"
        f"<div class='meta range'><span>Response time</span><span>peak {top} ms</span></div>"
    )


def site_card(item, checks, slots) -> str:
    icon, word = STATES[item["state"]]
    url = escape(item["url"])
    latency = "-" if item["latency_ms"] is None else f"{item['latency_ms']} ms"
    uptime = "-" if item["uptime_24h"] is None else f"{item['uptime_24h']:.2f}%"
    return (
        f"<section class='card {item['state']}'><div class='head'>"
        f"<div><h3>{escape(item['name'])}</h3><a href='{url}' rel='noreferrer'>{url}</a></div>"
        f"<span class='pill'><span class='icon'>{icon}</span>{word}</span></div>"
        f"{history_bars(checks, slots)}"
        f"<div class='meta range'><span>Last {len(checks)} checks</span><span>{uptime} uptime (24 h)</span><span>now {latency}</span></div>"
        f"{sparkline(checks)}</section>"
    )


def incident_card(x, now) -> str:
    resolved = x["resolved_at"]
    state = "up" if resolved else "down"
    length = duration(((resolved or now) - x["started_at"]).total_seconds())
    label = f"Resolved after {length}" if resolved else f"ONGOING for {length}"
    return (
        f"<div class='card incident {state}'><span class='icon'>{STATES[state][0]}</span><div>"
        f"<p><strong>{escape(x['monitor'])}</strong> &middot; {label}</p>"
        f"<p class='meta'>Started {utc(x['started_at'])} &middot; {escape(x['cause'])}</p></div></div>"
    )


def render(items, histories, incidents, slots, now=None) -> str:
    now = now or datetime.now(timezone.utc)
    state, headline = overall(items)
    uptimes = [i["uptime_24h"] for i in items if i["uptime_24h"] is not None]
    average = f"{sum(uptimes) / len(uptimes):.2f}%" if uptimes else "-"
    open_count = sum(i["incident_open"] for i in items)
    sites = "".join(site_card(i, histories.get(i["name"], []), slots) for i in items)
    past = "".join(incident_card(x, now) for x in incidents) or "<div class='card meta'>No incidents recorded.</div>"
    body = f"""<div class="card banner {state}" role="status"><span class="icon">{STATES[state][0]}</span>{headline}</div>
<div class="tiles">
<div class="card"><span class="meta">Sites</span><b>{len(items)}</b></div>
<div class="card"><span class="meta">Uptime, 24 h</span><b>{average}</b></div>
<div class="card"><span class="meta">Open incidents</span><b>{open_count}</b></div>
</div>
<h2>Services</h2>{sites}
<h2>Recent incidents</h2>{past}
<footer>Updated {utc(now)} &middot; refreshes every 30 seconds &middot; <a href="/api/status">JSON</a> &middot; <a href="/metrics">Metrics</a></footer>
{REFRESH}"""
    return layout(f"{headline} | Uptime Monitor", body)


# Reload every 30 s, but not while someone is typing in the search box.
REFRESH = """<script>setInterval(function(){var q=document.getElementById('q');
if(!q.value&&document.activeElement!==q)location.reload()},30000)</script>"""


def layout(title, body, query="") -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title><style>{STYLE}</style></head><body><main>
<h1>Uptime Monitor</h1><div class="sub">Live status of monitored services</div>
<form class="search" action="/analyse" method="get" role="search">
<input id="q" name="url" type="search" value="{escape(query)}" placeholder="Analyse a website, e.g. github.com" aria-label="Website to analyse" required maxlength="500">
<button type="submit">Analyse</button></form>
{body}
</main></body></html>"""


def finding(ok, name, detail) -> str:
    state = "up" if ok else "stale"
    return (f"<li class='{state}'><span class='icon'>{STATES[state][0]}</span>"
            f"<div><strong>{escape(name)}</strong><div class='meta'>{escape(detail)}</div></div></li>")


def render_analysis(query, result=None, error=None) -> str:
    back = "<p><a href='/'>&larr; Back to status</a></p>"
    if error:
        body = (f"<div class='card banner down' role='alert'><span class='icon'>{STATES['down'][0]}</span>"
                f"{escape(error)}</div>{back}")
        return layout("Analysis failed | Uptime Monitor", body, query)

    r = result
    state = "up" if r["up"] else "down"
    word = "Reachable" if r["up"] else "Returning an error"
    days = r["certificate_days"]
    checks = [finding(r["https"], "HTTPS", "The connection is encrypted" if r["https"] else "The connection is not encrypted")]
    if days is not None:
        checks.append(finding(days > 14, "Certificate", f"Expires in {days} days"))
    checks += [finding(found, name, why if found else f"Missing. {why}") for name, why, found in r["headers"]]
    present = sum(found for _, _, found in r["headers"])
    hops = " &rarr; ".join(escape(u) for u in r["redirects"] + [r["url"]]) if r["redirects"] else "None"
    body = f"""<div class="card banner {state}" role="status"><span class="icon">{STATES[state][0]}</span>{word}</div>
<div class="tiles">
<div class="card"><span class="meta">HTTP status</span><b>{r['status']}</b></div>
<div class="card"><span class="meta">Response time</span><b>{r['response_ms']} ms</b></div>
<div class="card"><span class="meta">Security headers</span><b>{present} of {len(r['headers'])}</b></div>
</div>
<div class="card" style="margin-top:.75rem"><dl><dt>Address</dt><dd>{escape(r['url'])}</dd><dt>IP</dt><dd>{escape(r['address'])}</dd>
<dt>Server</dt><dd>{escape(r['server'])}</dd><dt>Redirects</dt><dd>{hops}</dd></dl></div>
<h2>Security checks</h2><div class="card"><ul class="checks">{''.join(checks)}</ul></div>
<p class="meta">A single check from this server, not a full security audit. It is not saved or monitored.</p>{back}"""
    return layout(f"{r['url']} | Uptime Monitor", body, query)
