"""Private analytics dashboard for The Untold Clinical Trials.

Pulls events from the Google Sheet collector into a local SQLite file
(analytics/data/events.db) and shows them by date at http://localhost:8790.

    python3 analytics/dashboard.py init                 # make the read key and your copy of the collector
    python3 analytics/dashboard.py set-endpoint URL     # after deploying the collector (see README.md)
    python3 analytics/dashboard.py serve                # pull new data and open the dashboard
    python3 analytics/dashboard.py pull                 # pull only

Standard library only. config.json, data/ and collector.private.gs stay on this Mac.
"""
from __future__ import annotations

import argparse
import collections
import html
import json
import secrets
import sqlite3
import statistics
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "config.json"
DB = HERE / "data" / "events.db"
PRIVATE_GS = HERE / "collector.private.gs"
SITE = HERE.parent / "pipeline" / "site"
ENDPOINT_FILE = HERE.parent / "pipeline" / "analytics-endpoint.txt"
PORT = 8790
PULL_EVERY = 120  # seconds between automatic pulls while the dashboard is open

TABS = {
    "events": ["ts", "type", "path", "kind", "sid", "i", "nd", "nm", "ref", "utm", "device", "sw", "browser", "os", "lang", "tz", "val", "scroll", "detail"],
    "searches": ["ts", "kind", "q", "n", "f", "where", "nct"],
    "errors": ["ts", "kind", "path", "msg", "src", "line"],
}


# --- config and storage -----------------------------------------------------

def load_config() -> dict:
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {}


def save_config(cfg: dict) -> None:
    CONFIG.write_text(json.dumps(cfg, indent=1))
    CONFIG.chmod(0o600)


def db() -> sqlite3.Connection:
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB)
    for tab, cols in TABS.items():
        con.execute(f"create table if not exists {tab} ({', '.join(chr(34) + c + chr(34) + ' text' for c in cols)})")
    con.execute("create table if not exists meta (k text primary key, v text)")
    return con


def meta(con, k, v=None):
    if v is None:
        r = con.execute("select v from meta where k=?", (k,)).fetchone()
        return r[0] if r else None
    con.execute("insert or replace into meta values (?, ?)", (k, str(v)))


def pull(quiet: bool = False) -> dict:
    """Fetch rows added to the sheet since the last pull."""
    cfg = load_config()
    if not cfg.get("endpoint") or not cfg.get("key"):
        return {"error": "Not set up yet: run init and set-endpoint (see analytics/README.md)."}
    con = db()
    added = {}
    for tab, cols in TABS.items():
        nxt = int(meta(con, f"next_{tab}") or 2)
        added[tab] = 0
        for _ in range(50):  # at most 250,000 rows a pull
            url = cfg["endpoint"] + "?" + urllib.parse.urlencode({"key": cfg["key"], "tab": tab, "from": nxt})
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "untold-analytics/1"}), timeout=60) as r:
                    data = json.loads(r.read().decode())
            except Exception as ex:  # network, or the sheet is busy
                con.commit()
                return {"error": f"Could not reach the collector: {ex}", "added": added}
            if data.get("error"):
                return {"error": f"Collector said: {data['error']}", "added": added}
            rows = data.get("rows") or []
            if rows:
                con.executemany(f"insert into {tab} values ({', '.join('?' * len(cols))})",
                                [[("" if v is None else str(v)) for v in row[:len(cols)]] for row in rows])
                added[tab] += len(rows)
            nxt = data.get("next", nxt)
            meta(con, f"next_{tab}", nxt)
            if len(rows) < 5000:
                break
    meta(con, "pulled", time.time())
    con.commit()
    if not quiet:
        print("pulled", added)
    return {"added": added}


# --- aggregation --------------------------------------------------------------

LOCAL_TZ = datetime.now().astimezone().tzinfo


def local(ts: str) -> datetime | None:
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(LOCAL_TZ)
    except ValueError:
        return None


def num(v, default=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def load(con, tab, start: date | None, end: date, tests: bool = False):
    """Rows in the date range. Your own test visits are shown only when tests=True, and then on their own."""
    skip = set(load_config().get("exclude_sessions", []))  # sessions to leave out, e.g. your own tests
    out = []
    for row in con.execute(f"select * from {tab}"):
        d = dict(zip(TABS[tab], row))
        t = local(d["ts"])
        if not t or t.date() > end or (start and t.date() < start):
            continue
        # Local test visits (see README) are kept in the sheet but left out here.
        is_test = (d.get("sid", "") in skip or d.get("sid", "").startswith("test-") or d.get("where") == "local test"
                   or (tab == "errors" and d["kind"].startswith("test-")))
        if is_test != tests:
            continue
        if tab == "errors":
            d["kind"] = d["kind"].removeprefix("test-")
        d["dt"], d["day"] = t, t.date()
        out.append(d)
    return out


def names():
    """Trial headlines and topic names from the built site, to label pages."""
    out = {}
    try:
        for c in json.loads((SITE / "data" / "trials.json").read_text()):
            out[f"/trial/{c['nct']}.html"] = c["headline"]
        idx = json.loads((SITE / "assets" / "index.json").read_text())
        for q in idx["meta"]["q"]:
            out[f"/q/{q['slug']}.html"] = q["title"]
    except (OSError, KeyError, ValueError):
        pass
    out.update({"/": "Home", "/explore.html": "Search all trials", "/method.html": "How it works"})
    return out


def summarise(ev, se, er):
    pv = [e for e in ev if e["type"] == "pageview"]
    sessions = collections.defaultdict(lambda: {"pages": 0, "time": 0.0})
    for e in pv:
        sessions[e["sid"]]["pages"] += 1
    for e in ev:
        if e["type"] == "leave" and e["sid"] in sessions:
            sessions[e["sid"]]["time"] += num(e["val"])
    n_s = len(sessions)
    searches = [s for s in se if s["kind"] == "search"]
    return {
        "visitors": int(sum(num(e["nd"]) for e in pv)),
        "sessions": n_s,
        "views": len(pv),
        "pps": (len(pv) / n_s) if n_s else 0,
        "bounce": (sum(1 for s in sessions.values() if s["pages"] == 1) / n_s * 100) if n_s else 0,
        "dur": statistics.median([s["time"] for s in sessions.values()]) if n_s else 0,
        "searches": len(searches),
        "zero": sum(1 for s in searches if num(s["n"], -1) == 0),
        "clicks": sum(1 for s in se if s["kind"] == "click"),
        "errors": len(er),
    }


# --- rendering ----------------------------------------------------------------

def e(s) -> str:
    return html.escape(str(s), quote=True)


def fmt_dur(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 60}m {sec % 60:02d}s" if sec >= 60 else f"{sec}s"


def change(now: float, before: float, invert=False) -> str:
    if not before:
        return '<span class="chg">no earlier data</span>'
    pct = (now - before) / before * 100
    good = (pct < 0) if invert else (pct > 0)
    cls = "up" if good else ("down" if abs(pct) >= 1 else "")
    return f'<span class="chg {cls}">{"+" if pct >= 0 else ""}{pct:.0f}% vs previous period</span>'


def bars(title: str, days: list[date], values: list[float], fmtv=lambda v: f"{v:,.0f}") -> str:
    """One measure per day as thin navy bars, with a hover tooltip."""
    w, h, pad_l, pad_b = 640, 170, 40, 22
    n = max(1, len(days))
    top = max(values) if values and max(values) > 0 else 1
    step = (w - pad_l) / n
    bw = max(2.0, min(22.0, step - 2))
    grid = "".join(
        f'<line x1="{pad_l}" x2="{w}" y1="{h - pad_b - (h - pad_b - 10) * f:.1f}" y2="{h - pad_b - (h - pad_b - 10) * f:.1f}" class="grid"/>'
        f'<text x="{pad_l - 6}" y="{h - pad_b - (h - pad_b - 10) * f + 4:.1f}" class="ax" text-anchor="end">{fmtv(top * f) if (top * f) == int(top * f) or top > 10 else ""}</text>'
        for f in (0, .5, 1))
    marks, labels = [], []
    every = max(1, n // 8)
    for i, (d, v) in enumerate(zip(days, values)):
        x = pad_l + i * step + (step - bw) / 2
        bh = (h - pad_b - 10) * (v / top)
        y = h - pad_b - bh
        tip = f"{d.strftime('%a %d %b')}: {fmtv(v)}"
        r = min(4, bw / 2, bh)
        if bh > 0:
            marks.append(f'<path class="bar" d="M{x:.1f},{h - pad_b} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} H{x + bw - r:.1f} Q{x + bw:.1f},{y:.1f} {x + bw:.1f},{y + r:.1f} V{h - pad_b} Z"/>')
        marks.append(f'<rect class="hit" x="{pad_l + i * step:.1f}" y="0" width="{step:.1f}" height="{h - pad_b}" data-tip="{e(tip)}"/>')
        if i % every == 0:
            labels.append(f'<text x="{x + bw / 2:.1f}" y="{h - 6}" class="ax" text-anchor="middle">{d.strftime("%d %b")}</text>')
    return (f'<figure class="chart"><figcaption>{e(title)}</figcaption>'
            f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{e(title)} by day">{grid}{"".join(marks)}{"".join(labels)}</svg></figure>')


def table(title: str, head: list[str], rows: list[list], empty="Nothing yet.", note="") -> str:
    if not rows:
        body = f'<tr><td colspan="{len(head)}" class="muted">{e(empty)}</td></tr>'
    else:
        body = "".join("<tr>" + "".join(f'<td class="{"n" if isinstance(c, (int, float)) or (isinstance(c, str) and c[:1].isdigit() and j) else ""}">{c if isinstance(c, Raw) else e(c)}</td>' for j, c in enumerate(r)) + "</tr>" for r in rows)
    ths = "".join(f'<th class="{"n" if j else ""}">{e(h)}</th>' for j, h in enumerate(head))
    return f'<section class="card"><h3>{e(title)}</h3>{f"<p class=muted>{e(note)}</p>" if note else ""}<div class="scroll"><table><thead><tr>{ths}</tr></thead><tbody>{body}</tbody></table></div></section>'


class Raw(str):
    pass


KINDS = {"home": "Home", "search": "Search page", "topic": "Topic pages", "trial": "Trial pages", "method": "How it works",
         "404": "Page not found", "removed": "Removed trial", "other": "Other"}


def top(counter: collections.Counter, k=15):
    return counter.most_common(k)


def render(range_key: str, status: str, day: str = "", tests: bool = False) -> str:
    con = db()
    L = lambda tab, a, b: load(con, tab, a, b, tests)
    today = datetime.now(LOCAL_TZ).date()
    spans = {"7": 7, "30": 30, "90": 90}
    single = None
    if range_key == "day":
        try:
            single = min(date.fromisoformat(day), today)
        except ValueError:
            single = today
    if single:
        # One day: compare with the day before
        start = single
        prev = (single - timedelta(days=1), single - timedelta(days=1))
        today = single
    elif range_key in spans:
        n = spans[range_key]
        start = today - timedelta(days=n - 1)
        prev = (start - timedelta(days=n), start - timedelta(days=1))
    else:
        range_key, start, prev = "all", None, None
    ev, se, er = L("events", start, today), L("searches", start, today), L("errors", start, today)
    if start is None:
        range_key = "all"
        first = min([x["day"] for x in ev + se + er] or [today])
        start = first
    days = [start + timedelta(days=i) for i in range((today - start).days + 1)]
    s = summarise(ev, se, er)
    p = summarise(L("events", prev[0], prev[1]), L("searches", prev[0], prev[1]), L("errors", prev[0], prev[1])) if prev else None
    nm = names()

    def tile(label, val, key, invert=False, fmtv=lambda v: f"{v:,.0f}"):
        return (f'<div class="tile"><span class="lab">{label}</span><span class="big">{fmtv(s[key])}</span>'
                f'{change(s[key], p[key], invert).replace("previous period", "day before" if single else "previous period") if p else ""}</div>')

    tiles = "".join([
        tile("Visitors", 0, "visitors"), tile("Sessions", 0, "sessions"), tile("Page views", 0, "views"),
        tile("Pages per session", 0, "pps", fmtv=lambda v: f"{v:.1f}"),
        tile("Median session", 0, "dur", fmtv=fmt_dur),
        tile("Bounce rate", 0, "bounce", invert=True, fmtv=lambda v: f"{v:.0f}%"),
        tile("Searches", 0, "searches"),
        tile("Searches with no results", 0, "zero", invert=True),
        tile("Errors", 0, "errors", invert=True),
    ])

    # per-day series
    by_day = {d: summarise([x for x in ev if x["day"] == d], [x for x in se if x["day"] == d], [x for x in er if x["day"] == d]) for d in days}
    charts = "".join([
        bars("Visitors", days, [by_day[d]["visitors"] for d in days]),
        bars("Page views", days, [by_day[d]["views"] for d in days]),
        bars("Sessions", days, [by_day[d]["sessions"] for d in days]),
        bars("Searches", days, [by_day[d]["searches"] for d in days]),
        bars("Errors and missing pages", days, [by_day[d]["errors"] for d in days]),
    ])
    hours = collections.Counter(x["dt"].hour for x in ev if x["type"] == "pageview")
    hour_chart = bars_hours(hours, "Page views by hour of day (your time)", "page views")
    if single:
        # A single day has one bar per measure, so show the day hour by hour instead
        by_hour = {hr: summarise([x for x in ev if x["dt"].hour == hr], [x for x in se if x["dt"].hour == hr],
                                 [x for x in er if x["dt"].hour == hr]) for hr in range(24)}
        charts = "".join([
            bars_hours(collections.Counter({hr: v["visitors"] for hr, v in by_hour.items()}), "Visitors by hour", "visitors"),
            bars_hours(collections.Counter({hr: v["sessions"] for hr, v in by_hour.items()}), "Sessions by hour", "sessions"),
            bars_hours(collections.Counter({hr: v["searches"] for hr, v in by_hour.items()}), "Searches by hour", "searches"),
            bars_hours(collections.Counter({hr: v["errors"] for hr, v in by_hour.items()}), "Errors and missing pages by hour", "errors"),
        ])

    daily_rows = [[d.strftime("%a %d %b %Y"), v["visitors"], v["sessions"], v["views"], f"{v['pps']:.1f}", f"{v['bounce']:.0f}%",
                   fmt_dur(v["dur"]), v["searches"], v["zero"], v["errors"]] for d, v in sorted(by_day.items(), reverse=True)]
    if single:
        daily_rows = [[f"{hr:02d}:00–{hr:02d}:59", v["visitors"], v["sessions"], v["views"], f"{v['pps']:.1f}", f"{v['bounce']:.0f}%",
                       fmt_dur(v["dur"]), v["searches"], v["zero"], v["errors"]] for hr, v in by_hour.items() if v["views"] or v["searches"] or v["errors"]]

    pv = [x for x in ev if x["type"] == "pageview"]
    # A page can report its time in pieces (the tab was hidden and shown again):
    # add the pieces of one page view together, and keep its deepest scroll.
    views = collections.defaultdict(lambda: [0.0, 0.0])
    for x in ev:
        if x["type"] == "leave":
            v = views[(x["sid"], x["i"], x["path"])]
            v[0] += num(x["val"])
            v[1] = max(v[1], num(x["scroll"]))
    leave = collections.defaultdict(list)
    scroll = collections.defaultdict(list)
    for (_sid, _i, pth), (secs, sc) in views.items():
        leave[pth].append(secs)
        scroll[pth].append(sc)

    def page_label(path):
        name = nm.get(path)
        return Raw(f'{e(name)}<span class="path">{e(path)}</span>') if name else path

    pages = collections.Counter(x["path"] for x in pv)
    page_rows = [[page_label(pth), c, fmt_dur(statistics.median(leave[pth])) if leave[pth] else "–",
                  f"{statistics.median(scroll[pth]):.0f}%" if scroll[pth] else "–"] for pth, c in top(pages, 20)]
    kinds = collections.Counter(x["kind"] for x in pv)
    entry = collections.Counter(x["path"] for x in pv if x["i"] in ("1", "1.0"))
    refs = collections.Counter(x["ref"] or "Direct or unknown" for x in pv if x["i"] in ("1", "1.0"))
    utm = collections.Counter(x["utm"] for x in pv if x["utm"])
    searches = [x for x in se if x["kind"] == "search"]
    q = collections.Counter(x["q"] for x in searches)
    qres = collections.defaultdict(list)
    for x in searches:
        qres[x["q"]].append(num(x["n"]))
    zero = collections.Counter(x["q"] for x in searches if num(x["n"], -1) == 0)
    clicks = collections.Counter(x["nct"] for x in se if x["kind"] == "click")
    filt = collections.Counter(f for x in se if x["kind"] in ("search", "filter") for f in (x["f"] or "").split() if f)
    where = collections.Counter(x["where"] for x in searches)
    dev = collections.Counter(x["device"] for x in pv)
    br = collections.Counter(x["browser"] for x in pv)
    oss = collections.Counter(x["os"] for x in pv)
    lang = collections.Counter(x["lang"] for x in pv)
    tz = collections.Counter(x["tz"] or "Unknown" for x in pv)
    out = collections.Counter(x["detail"] for x in ev if x["type"] == "outbound")
    dl = collections.Counter(x["detail"] for x in ev if x["type"] == "download")
    perf = collections.defaultdict(list)
    for x in ev:
        if x["type"] == "perf":
            perf[x["kind"]].append(num(x["val"]))
    errs = collections.Counter((x["kind"], x["msg"], x["src"]) for x in er if x["kind"] != "404")
    last_seen = {}
    for x in er:
        last_seen[(x["kind"], x["msg"], x["src"])] = max(last_seen.get((x["kind"], x["msg"], x["src"]), x["dt"]), x["dt"])
    missing = collections.Counter(x["path"] for x in er if x["kind"] == "404")
    sessions_n = s["sessions"] or 1

    def pct(c, total):
        return f"{c / total * 100:.0f}%" if total else "–"

    sections = [
        f'<h2>{"Hour by hour" if single else "Day by day"}</h2>', f'<div class="charts">{hour_chart if single else ""}{charts}{"" if single else hour_chart}</div>',
        table("Every hour" if single else "Every day", ["Hour" if single else "Date", "Visitors", "Sessions", "Page views", "Pages / session", "Bounce", "Median session", "Searches", "No results", "Errors"], daily_rows),
        '<h2>Pages</h2><div class="two">',
        table("Most viewed pages", ["Page", "Views", "Median time", "Median scroll"], page_rows),
        table("Page types", ["Type", "Views", "Share"], [[KINDS.get(k, k), c, pct(c, len(pv))] for k, c in top(kinds)]),
        table("Where visits start", ["First page", "Sessions"], [[page_label(k), c] for k, c in top(entry)]),
        table("Where visitors came from", ["Source", "Sessions", "Share"], [[k, c, pct(c, sessions_n)] for k, c in top(refs)]
              + [[f"utm: {k}", c, pct(c, sessions_n)] for k, c in top(utm, 5)]),
        '</div><h2>Searches</h2><div class="two">',
        table("Top searches", ["Search", "Times", "Median results"], [[k, c, f"{statistics.median(qres[k]):.0f}"] for k, c in top(q, 25)],
              note="Recorded without any link to the visitor."),
        table("Searches that found nothing", ["Search", "Times"], [[k, c] for k, c in top(zero, 25)],
              note="Ideas for new trials, topics or synonyms."),
        table("Trials opened from search results", ["Trial", "Clicks"], [[page_label(f"/trial/{k}.html"), c] for k, c in top(clicks)]),
        table("Filters used", ["Filter", "Times"], [[k.replace("=", ": "), c] for k, c in top(filt)]),
        table("Where people search", ["Place", "Searches"], [[k, c] for k, c in top(where)]),
        '</div><h2>Visitors</h2><div class="three">',
        table("Devices", ["Device", "Views", "Share"], [[k, c, pct(c, len(pv))] for k, c in top(dev)]),
        table("Browsers", ["Browser", "Views", "Share"], [[k, c, pct(c, len(pv))] for k, c in top(br)]),
        table("Systems", ["System", "Views", "Share"], [[k, c, pct(c, len(pv))] for k, c in top(oss)]),
        table("Languages", ["Language", "Views"], [[k or "Unknown", c] for k, c in top(lang, 10)]),
        table("Time zones (rough location)", ["Time zone", "Views"], [[k, c] for k, c in top(tz, 12)]),
        table("Page load time", ["Page type", "Median", "Pages"], [[KINDS.get(k, k), f"{statistics.median(v) / 1000:.1f}s", len(v)] for k, v in sorted(perf.items())]),
        '</div><h2>Clicks out and downloads</h2><div class="two">',
        table("Links followed to other sites", ["Site", "Clicks"], [[k, c] for k, c in top(out)]),
        table("Data downloads", ["File", "Downloads"], [[k, c] for k, c in top(dl)]),
        '</div><h2>Errors</h2><div class="two">',
        table("Errors in visitors' browsers", ["Kind", "Message", "Where", "Count", "Last seen"],
              [[k[0], k[1], k[2], c, last_seen[k].strftime("%d %b %H:%M")] for k, c in top(errs, 20)], empty="No errors. "),
        table("Missing pages (404)", ["Address", "Count"], [[k, c] for k, c in top(missing, 20)], empty="No missing pages."),
        '</div>',
    ]
    pulled = meta(con, "pulled")
    when = datetime.fromtimestamp(float(pulled)).strftime("%d %b %Y, %H:%M") if pulled else "never"
    tq = "&tests=1" if tests else ""
    nav = "".join(f'<a href="?range={k}{tq}" class="{"on" if k == range_key else ""}">{lbl}</a>' for k, lbl in (("7", "7 days"), ("30", "30 days"), ("90", "90 days"), ("all", "All time")))
    pick = single or datetime.now(LOCAL_TZ).date()
    real_today = datetime.now(LOCAL_TZ).date()
    step = lambda dd: f'?range=day&d={dd.isoformat()}{tq}'
    nav += (f'<form class="day{" on" if single else ""}" action="/" method="get"><input type="hidden" name="range" value="day">{'<input type="hidden" name="tests" value="1">' if tests else ''}'
            f'<a class="arrow" href="{step(pick - timedelta(days=1))}" aria-label="Day before">‹</a>'
            f'<input type="date" name="d" value="{pick.isoformat()}" max="{real_today.isoformat()}" aria-label="Pick a day" onchange="this.form.submit()">'
            + (f'<a class="arrow" href="{step(pick + timedelta(days=1))}" aria-label="Next day">›</a>' if pick < real_today else '<span class="arrow off">›</span>')
            + '</form>')
    here = f"?range={range_key}" + (f"&d={single.isoformat()}" if single else "")
    mode = (f'<div class="testmode"><strong>Showing only your test visits</strong> (from localhost). Real visitors are hidden. '
            f'<a href="{here}">Back to real visitors</a></div>' if tests else
            f'<p class="status"><a href="{here}&tests=1">Show my test visits instead</a></p>')
    return PAGE.format(here=e(here + tq), mode=mode, nav=nav, tiles=tiles, sections="".join(sections), when=e(when), status=e(status),
                       span=e(days[0].strftime('%A %d %b %Y') if single else f"{days[0].strftime('%d %b %Y')} – {days[-1].strftime('%d %b %Y')}"))


def tick(v: float) -> str:
    """Axis label; skip fractions like 0.5 when the counts are small."""
    return f"{v:,.0f}" if v == int(v) or v > 10 else ""


def bars_hours(hours: collections.Counter, title: str, unit: str) -> str:
    vals = [hours.get(hr, 0) for hr in range(24)]
    w, h, pad_l, pad_b = 640, 170, 40, 22
    topv = max(vals) or 1
    step = (w - pad_l) / 24
    bw = step - 4
    out = []
    for hr, v in enumerate(vals):
        x = pad_l + hr * step + 2
        bh = (h - pad_b - 10) * v / topv
        y = h - pad_b - bh
        r = min(4, bw / 2, bh)
        if bh > 0:
            out.append(f'<path class="bar" d="M{x:.1f},{h - pad_b} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} H{x + bw - r:.1f} Q{x + bw:.1f},{y:.1f} {x + bw:.1f},{y + r:.1f} V{h - pad_b} Z"/>')
        out.append(f'<rect class="hit" x="{pad_l + hr * step:.1f}" y="0" width="{step:.1f}" height="{h - pad_b}" data-tip="{hr:02d}:00–{hr:02d}:59: {v:,} {unit}"/>')
        if hr % 3 == 0:
            out.append(f'<text x="{x + bw / 2:.1f}" y="{h - 6}" class="ax" text-anchor="middle">{hr:02d}:00</text>')
    grid = "".join(f'<line x1="{pad_l}" x2="{w}" y1="{h - pad_b - (h - pad_b - 10) * f:.1f}" y2="{h - pad_b - (h - pad_b - 10) * f:.1f}" class="grid"/>'
                   f'<text x="{pad_l - 6}" y="{h - pad_b - (h - pad_b - 10) * f + 4:.1f}" class="ax" text-anchor="end">{tick(topv * f)}</text>' for f in (0, .5, 1))
    return f'<figure class="chart"><figcaption>{e(title)}</figcaption><svg viewBox="0 0 {w} {h}" role="img" aria-label="{e(title)}">{grid}{"".join(out)}</svg></figure>'


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex">
<title>Analytics · The Untold Clinical Trials</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter+Tight:wght@600&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<style>
:root{{--bg:#C9D4E0;--bg2:#BCC9D7;--card:#fff;--line:#B0BFCF;--ink:#141821;--ink2:#232A36;--mute:#4A5363;--accent:#1B2B4B;--gold:#B39A55;--gold-ink:#5A4920;--good:#1E6B45;--bad:#9B2C2C}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 Inter,system-ui,sans-serif;-webkit-font-smoothing:antialiased}}
header{{position:sticky;top:0;z-index:5;background:rgba(201,212,224,.92);backdrop-filter:blur(12px);border-bottom:1px solid var(--line)}}
.wrap{{max-width:1240px;margin:0 auto;padding:0 28px}}
.bar-top{{display:flex;flex-wrap:wrap;gap:12px 24px;align-items:center;justify-content:space-between;padding:14px 0}}
.brand{{font-family:'Inter Tight',Inter,sans-serif;font-weight:600;font-size:18px;letter-spacing:-.02em}}.brand i{{display:inline-block;width:8px;height:8px;background:var(--gold);transform:rotate(45deg);margin-right:10px}}
nav a{{display:inline-block;padding:7px 13px;border-radius:8px;color:var(--ink2);text-decoration:none;font-weight:500}}nav a.on{{background:var(--accent);color:#fff}}nav a:hover:not(.on){{background:var(--bg2)}}
nav{{display:flex;flex-wrap:wrap;align-items:center;gap:4px}}
form.day{{display:inline-flex;align-items:center;gap:2px;margin-left:10px;padding:3px;border-radius:10px;border:1px solid var(--line)}}form.day.on{{border-color:var(--accent);background:#fff}}
form.day input{{font:500 14px Inter,sans-serif;color:var(--ink);border:0;background:transparent;padding:4px 6px;font-variant-numeric:tabular-nums}}
form.day .arrow{{padding:4px 10px;font-size:18px;line-height:1}}form.day .arrow.off{{color:var(--line)}}
h1{{font-family:'Inter Tight',Inter,sans-serif;font-weight:600;font-size:40px;letter-spacing:-.04em;margin:34px 0 4px}}
h2{{font-family:'Inter Tight',Inter,sans-serif;font-weight:600;font-size:24px;letter-spacing:-.03em;margin:44px 0 14px}}
h3{{margin:0 0 10px;font-size:15px;font-weight:600}}
.muted{{color:var(--mute);font-size:13px;margin:0 0 8px}}.status{{color:var(--mute);font-size:13px}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:14px;margin-top:22px}}
.tile,.card,.chart{{background:var(--card);border:1px solid var(--line);border-radius:14px;box-shadow:0 1px 2px rgba(14,17,22,.04),0 8px 24px rgba(14,17,22,.06)}}
.tile{{padding:16px 18px;display:flex;flex-direction:column;gap:4px}}
.lab{{font-size:12px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--gold-ink)}}
.big{{font-family:'Inter Tight',Inter,sans-serif;font-size:32px;font-weight:600;letter-spacing:-.03em;font-variant-numeric:tabular-nums}}
.chg{{font-size:12.5px;color:var(--mute)}}.chg.up{{color:var(--good)}}.chg.down{{color:var(--bad)}}
.charts{{display:grid;grid-template-columns:repeat(auto-fill,minmax(520px,1fr));gap:14px}}
.chart{{margin:0;padding:14px 16px 8px}}figcaption{{font-weight:600;margin-bottom:4px}}
svg{{width:100%;height:auto;display:block}}.bar{{fill:var(--accent)}}.grid{{stroke:#E3E8EF;stroke-width:1}}.ax{{font-size:10.5px;fill:var(--mute);font-variant-numeric:tabular-nums}}
.hit{{fill:transparent;cursor:default}}.hit:hover{{fill:rgba(27,43,75,.07)}}
#tip{{position:fixed;pointer-events:none;background:var(--ink);color:#fff;font-size:12.5px;padding:6px 9px;border-radius:7px;opacity:0;transition:opacity .1s;z-index:9;font-variant-numeric:tabular-nums}}
.card{{padding:16px 18px;margin-bottom:14px}}.two{{display:grid;grid-template-columns:repeat(auto-fill,minmax(520px,1fr));gap:0 14px}}
.three{{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:0 14px}}
.scroll{{overflow:auto;max-height:520px}}table{{width:100%;border-collapse:collapse;font-size:14px}}
th{{text-align:left;font-size:12px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--mute);border-bottom:1px solid var(--line);padding:6px 8px;position:sticky;top:0;background:#fff}}
td{{padding:7px 8px;border-bottom:1px solid #EDF0F4;vertical-align:top}}td.n,th.n{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}
.testmode{{margin:14px 0 0;padding:12px 16px;border-radius:12px;background:#FFF6DA;border:1px solid #E5D39A;color:var(--ink)}}.status a,.testmode a{{color:var(--accent);font-weight:600}}
.path{{display:block;font-size:12px;color:var(--mute)}}
footer{{color:var(--mute);font-size:13px;padding:40px 0 60px}}
@media (max-width:700px){{.charts,.two,.three{{grid-template-columns:1fr}}}}
</style></head><body>
<header><div class="wrap bar-top"><span class="brand"><i></i>The Untold Clinical Trials · Analytics</span><nav>{nav}</nav></div></header>
<main class="wrap">
<h1>Site analytics</h1>
<p class="status">{span} · Last pulled from the sheet: {when}. <a href="{here}&refresh=1">Pull now</a>. {status}</p>
{mode}
<div class="tiles">{tiles}</div>
{sections}
<footer>Private to this Mac. Visitors are counted once per day per browser without any ID; sessions use a random ID that ends when the tab closes; searches carry no visitor link. Times are shown in your time zone.</footer>
</main>
<div id="tip" role="tooltip"></div>
<script>
var tip=document.getElementById('tip');
document.addEventListener('mousemove',function(ev){{var t=ev.target.closest&&ev.target.closest('[data-tip]');if(!t){{tip.style.opacity=0;return;}}tip.textContent=t.dataset.tip;tip.style.left=Math.min(innerWidth-tip.offsetWidth-8,ev.clientX+12)+'px';tip.style.top=(ev.clientY-34)+'px';tip.style.opacity=1;}});
</script>
</body></html>"""


# --- commands ------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path not in ("/", "/index.html"):
            self.send_error(404)
            return
        params = urllib.parse.parse_qs(u.query)
        status = ""
        con = db()
        last = float(meta(con, "pulled") or 0)
        if "refresh" in params or time.time() - last > PULL_EVERY:
            r = pull(quiet=True)
            status = r.get("error", "") or (f"New rows: {sum(r['added'].values()):,}." if r.get("added") else "")
        page = render(params.get("range", ["30"])[0], status, params.get("d", [""])[0], params.get("tests", [""])[0] == "1").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def log_message(self, *a):
        pass


def cmd_init():
    cfg = load_config()
    cfg.setdefault("key", secrets.token_urlsafe(24))
    save_config(cfg)
    gs = (HERE / "collector.gs").read_text().replace("PASTE_READ_KEY_HERE", cfg["key"], 1)
    PRIVATE_GS.write_text(gs)
    PRIVATE_GS.chmod(0o600)
    print(f"Read key saved in {CONFIG.name}. Your copy of the collector, with the key filled in, is {PRIVATE_GS}")


def cmd_set_endpoint(url: str):
    url = url.strip()
    if not url.startswith("https://script.google.com/macros/s/") or not url.endswith("/exec"):
        sys.exit("That doesn't look like an Apps Script web app address (https://script.google.com/macros/s/…/exec).")
    cfg = load_config()
    cfg["endpoint"] = url
    save_config(cfg)
    ENDPOINT_FILE.write_text(url + "\n")
    print(f"Saved. The site will send visits there after the next build (python3 -m tested.site), commit and push.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    se = sub.add_parser("set-endpoint")
    se.add_argument("url")
    sub.add_parser("pull")
    sv = sub.add_parser("serve")
    sv.add_argument("--port", type=int, default=PORT)
    a = ap.parse_args()
    if a.cmd == "init":
        cmd_init()
    elif a.cmd == "set-endpoint":
        cmd_set_endpoint(a.url)
    elif a.cmd == "pull":
        r = pull()
        if r.get("error"):
            sys.exit(r["error"])
    elif a.cmd == "serve":
        print(f"Analytics dashboard: http://localhost:{a.port}  (Ctrl+C to stop)")
        ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
