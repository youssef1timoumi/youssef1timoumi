#!/usr/bin/env python3
"""Draw stats.svg -- the contribution calendar, in the portrait's characters.

Standard library only, so the workflow needs no install step.

The total has to match the one GitHub prints above the calendar on the profile.
That one covers whole weeks: this week, plus the 52 before it, from a Sunday.
A plain "last 365 days" comes out up to six days short.

So the public calendar at github.com/users/<login>/contributions is the source:
it is what visitors see, and it needs no token. If it can't be read and
GITHUB_TOKEN is set, the GraphQL API is asked for the same 53 weeks.

Env:
  GH_LOGIN      user to summarise (default: youssef1timoumi)
  GITHUB_TOKEN  optional; only used when the public page fails
"""
import base64
import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from html import unescape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_DIR = os.path.join(ROOT, "scripts", "fonts")
OUT = os.path.join(ROOT, "stats.svg")
LOGIN = os.environ.get("GH_LOGIN") or "youssef1timoumi"

WIDTH, HEIGHT = 846, 196
COL_W, ROW_H = WIDTH / 53, 17
GRID_Y = 62             # baseline of the Sunday row
GLYPH = 15
# Quiet to busy, from the portrait's ramp. Upper bounds are contributions a day.
STEPS = [(0, "."), (2, ":"), (5, "+"), (10, "#"), (None, "@")]
REVEAL = 1.30           # seconds; matches the portrait's typing cadence
UA = "profile-stats"

# The portrait's ink is the data ink, so the whole header reads as one material.
LIGHT = dict(data="#6e7681", emph="#424a53", dim="#59636e")
DARK = dict(data="#c9d1d9", emph="#f0f6fc", dim="#9198a1")
MONO = ("JBMono,ui-monospace,SFMono-Regular,Menlo,Consolas,"
        "&apos;Liberation Mono&apos;,monospace")

QUERY = """
query($login: String!, $a: DateTime!, $b: DateTime!, $c: DateTime!, $d: DateTime!) {
  user(login: $login) {
    older: contributionsCollection(from: $a, to: $b) { ...days }
    newer: contributionsCollection(from: $c, to: $d) { ...days }
  }
}
fragment days on ContributionsCollection {
  contributionCalendar {
    weeks { contributionDays { contributionCount date } }
  }
}
"""


# ------------------------------------------------------------------ data

def first_day(today):
    """The Sunday GitHub's calendar starts on: 52 weeks before this week's."""
    return today - timedelta(days=(today.weekday() + 1) % 7 + 364)


def get(url, headers=None, data=None):
    req = urllib.request.Request(url, data=data,
                                 headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def from_api(token):
    # 53 weeks is more than the one year the API takes at once, hence halves.
    today = datetime.now(timezone.utc).date()
    start = first_day(today)
    middle = start + timedelta(days=182)
    body = json.dumps({"query": QUERY, "variables": {
        "login": LOGIN,
        "a": f"{start}T00:00:00Z",
        "b": f"{middle - timedelta(days=1)}T23:59:59Z",
        "c": f"{middle}T00:00:00Z",
        "d": f"{today}T23:59:59Z"}}).encode()
    payload = json.loads(get("https://api.github.com/graphql",
                             {"Authorization": f"bearer {token}",
                              "Content-Type": "application/json"}, body))
    if payload.get("errors"):
        raise RuntimeError(f"GraphQL errors: {payload['errors']}")
    user = (payload.get("data") or {}).get("user")
    if not user:
        raise RuntimeError(f"no such user: {LOGIN}")
    days = {}
    for half, lo, hi in (("older", start, middle - timedelta(days=1)),
                         ("newer", middle, today)):
        for week in user[half]["contributionCalendar"]["weeks"]:
            for d in week["contributionDays"]:
                if str(lo) <= d["date"] <= str(hi):
                    days[d["date"]] = d["contributionCount"]
    return sorted(days.items())


def from_page():
    """The calendar GitHub renders on the profile, without a token.

    The <td> carries the date, the <tool-tip> that points at it carries the
    count -- 'No contributions on ...' or 'N contributions on ...'.
    """
    html = get(f"https://github.com/users/{LOGIN}/contributions").decode()
    counts = {}
    for cell, text in re.findall(
            r'<tool-tip[^>]*\bfor="(contribution-day-component-[\d-]+)"[^>]*>'
            r'([^<]*)</tool-tip>', html):
        m = re.match(r"\s*([\d,]+)\s+contribution", unescape(text))
        counts[cell] = int(m.group(1).replace(",", "")) if m else 0

    days = []
    for td in re.findall(r"<td[^>]*ContributionCalendar-day[^>]*>", html):
        date = re.search(r'data-date="([\d-]+)"', td)
        cell = re.search(r'id="(contribution-day-component-[\d-]+)"', td)
        if date:
            days.append((date.group(1), counts.get(cell.group(1) if cell
                                                   else "", 0)))
    if not days:
        raise RuntimeError(f"could not read the calendar for {LOGIN}")

    # The page prints its own total. If the days don't add up to it, the markup
    # changed: better to stop than to publish a number that contradicts it.
    said = re.search(r"([\d,]+)\s+contributions?\s+in the last year", html)
    total = sum(c for _, c in days)
    if not said or int(said.group(1).replace(",", "")) != total:
        raise RuntimeError(f"calendar adds up to {total}, the page says "
                           f"{said.group(1) if said else 'nothing'}")
    return sorted(days)


def collect():
    try:
        return from_page()
    except Exception as exc:                          # noqa: BLE001
        token = os.environ.get("GITHUB_TOKEN")
        if not token:
            raise
        print(f"public calendar failed ({exc}); asking the API")
        return from_api(token)


# --------------------------------------------------------------- drawing

def font_face(filename, weight):
    """One @font-face with the subset inlined.

    An external font URL cannot work here: the SVG is loaded through <img>,
    and browsers refuse to fetch subresources for an image document.
    """
    with open(os.path.join(FONT_DIR, filename), "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    return (f"@font-face{{font-family:JBMono;font-style:normal;"
            f"font-weight:{weight};font-display:block;"
            f"src:url(data:font/woff2;base64,{b64}) format('woff2')}}")


def style():
    def ink(t):
        return (f".d{{fill:{t['data']}}}.e{{fill:{t['emph']}}}"
                f".m{{fill:{t['dim']}}}")
    return (f"<style>{font_face('jbmono-400.woff2', 400)}"
            f"{font_face('jbmono-600.woff2', 600)}{ink(LIGHT)}.z{{opacity:.45}}"
            f"@media(prefers-color-scheme:dark){{{ink(DARK)}}}</style>")


def text(x, y, body, size, cls, anchor="start", bold=False):
    a = f' text-anchor="{anchor}"' if anchor != "start" else ""
    w = ' font-weight="600"' if bold else ""
    return f'<text x="{x}" y="{y}" class="{cls}" font-size="{size}"{a}{w}>{body}</text>'


def glyph(count):
    return next(g for top, g in STEPS if top is None or count <= top)


def draw(days):
    total = sum(c for _, c in days)
    active = sum(1 for _, c in days if c)
    first = datetime.fromisoformat(days[0][0]).date()

    p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" '
         f'height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" '
         f'font-family="{MONO}">', style()]

    p.append(f'<clipPath id="cal"><rect y="0" height="{HEIGHT}" width="0">'
             f'<animate attributeName="width" from="0" to="{WIDTH}" '
             f'begin="0.3s" dur="{REVEAL}s" fill="freeze"/></rect></clipPath>'
             '<g clip-path="url(#cal)">')
    cells, month, label_end = [], None, 0
    for d, count in days:
        date = datetime.fromisoformat(d).date()
        col, row = divmod((date - first).days, 7)
        x = (col + 0.5) * COL_W
        if row == 0 and date.month != month:
            # A month with only its last days on show has no room for a name.
            if x >= label_end and not (col == 0 and date.day > 14):
                p.append(text(f"{col * COL_W:.1f}", 34, date.strftime("%b"),
                              12, "m"))
                label_end = x + 2 * COL_W
            month = date.month
        cls = ("m z" if count == 0 else "d" if count <= 5 else "e")
        cells.append(text(f"{x:.1f}", GRID_Y + row * ROW_H, glyph(count),
                          GLYPH, cls, "middle", bold=count > 5))
    p += cells
    p.append("</g>")

    foot = HEIGHT - 8
    p.append(text(0, foot, f'<tspan class="e" font-weight="600">{total:,}'
                  f'</tspan> contributions in the last year, on '
                  f'<tspan class="e" font-weight="600">{active}</tspan> days',
                  14, "m"))
    p.append(text(WIDTH, foot, "less " + " ".join(g for _, g in STEPS)
                  + " more", 14, "m", "end"))
    p.append("</svg>")
    return "".join(p), total, active


def main():
    svg, total, active = draw(collect())
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"stats.svg: {total} contributions on {active} days")


if __name__ == "__main__":
    main()
