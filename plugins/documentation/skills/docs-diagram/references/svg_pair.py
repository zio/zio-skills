#!/usr/bin/env python3
"""Draw one docs diagram as a light + dark SVG pair, then check both files.

Copy this file to a scratch folder (never into the docs repo), replace the example in DIAGRAMS
with your diagrams (round 1 needs two options: register both), keep the helpers. Both themes come
from the same function, so their geometry cannot drift.

    python3 svg_pair.py <out-dir> <zio|zio-http|zio-blocks> [name ...]

writes <out-dir>/<name>-light.svg and <name>-dark.svg for each name (default: all), prints one
CHECK line per file, and exits non-zero if any check fails. The desc of each diagram is also the
page's alt text: copy it from here, so the two never differ.

Palette: the "colour by role" values of the newest merged zio.dev diagrams (stream-buffer,
mvar-states, cyclicbarrier-*), with each site's neutral colours from its merged diagrams and
website/src/css/custom.css. Each role keeps its meaning across a whole series of diagrams.
"""
import math
import os
import re
import sys
import xml.etree.ElementTree as ET

SANS = "Inter, system-ui, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
MAX_W = 760

# Per-site differences seen in merged diagrams: corner radius, code font, and the neutral colours
# (text, muted text, arrows, plain cards), which follow each site's own theme. The role colours
# below are shared. zio-http and zio-blocks diagrams so far use neutral cards plus one accent.
SITES = {
    "zio": dict(rx=12, mono=MONO, light={}, dark={}),
    "zio-http": dict(
        rx=10, mono="'JetBrains Mono', " + MONO,
        light=dict(text="#0b1020", muted="#3a4254", arrow="#5a6376", card="#f5f7fa",
                   card_stroke='stroke="#c9ced8"', green="#0b7a50"),
        dark=dict(text="#e8eaf0", muted="#a3abbf", arrow="#8a93a8", card="#11182b",
                  card_stroke='stroke="#2a3348"', green="#3ddc97"),
    ),
    "zio-blocks": dict(
        rx=0, mono=MONO,
        light=dict(text="#141a2e", muted="#4a5470", arrow="#5b6580", card="#f3f5fc",
                   card_stroke='stroke="#2d3f8f"'),
        dark=dict(text="#f3f5fc", muted="#a9b1ce", arrow="#9aa3c0", card="#1a2140",
                  card_stroke='stroke="#4b5fc4"'),
    ),
}

LIGHT = dict(
    name="light", text="#111827", muted="#4b5563", arrow="#9ca3af",
    card="#ffffff", card_stroke='stroke="#e5e7eb"', shadow=True,
    blue="#2563eb", amber="#d97706", green="#16a34a", red="#dc2626", indigo="#6366f1",
    tint_fill=0.08, tint_stroke=0.45,
)
DARK = dict(
    name="dark", text="#f3f4f6", muted="#9ca3af", arrow="#6b7280",
    card="#1c1c1f", card_stroke='stroke="#ffffff" stroke-opacity="0.12"', shadow=False,
    blue="#60a5fa", amber="#fbbf24", green="#4ade80", red="#f87171", indigo="#818cf8",
    tint_fill=0.14, tint_stroke=0.5,
)
# Roles: blue = running / the main path, amber = waiting, green = wake-up or hand-over,
# red = failure or broken, indigo = state of the structure (count, owner, value).
# Never let a role be told by colour alone: pair amber with a dashed line and the word "waits",
# red with a dashed border and a word such as "broken".

SITE = SITES["zio"]


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def rich(s, size):
    """`code` becomes a monospace tspan, **x** becomes bold."""
    out = []
    for i, part in enumerate(s.split("`")):
        if not part:
            continue
        if i % 2:
            out.append(f'<tspan font-family="{SITE["mono"]}" font-size="{round(size * 0.95, 1)}">{esc(part)}</tspan>')
            continue
        for j, b in enumerate(part.split("**")):
            if b:
                out.append(f'<tspan font-weight="600">{esc(b)}</tspan>' if j % 2 else esc(b))
    return "".join(out)


def text(x, y, s, fill, size=14, anchor="start", weight=None):
    w = f' font-weight="{weight}"' if weight else ""
    return f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" fill="{fill}"{w}>{rich(s, size)}</text>'


def card(P, x, y, w, h, role=None, dashed=False):
    """A box. role=None is a neutral card; a role tints it with that role's colour."""
    dash = ' stroke-dasharray="5 4"' if dashed else ""
    rx = SITE["rx"]
    if role is None:
        shadow = ' filter="url(#shadow)"' if P["shadow"] else ""
        return (f'<rect x="{x + .5}" y="{y + .5}" width="{w - 1}" height="{h - 1}" rx="{rx}" '
                f'fill="{P["card"]}" {P["card_stroke"]} stroke-width="1"{dash}{shadow}/>')
    c = P[role]
    return (f'<rect x="{x + .5}" y="{y + .5}" width="{w - 1}" height="{h - 1}" rx="{rx}" fill="{c}" '
            f'fill-opacity="{P["tint_fill"]}" stroke="{c}" stroke-opacity="{P["tint_stroke"]}" '
            f'stroke-width="1.5"{dash}/>')


def arrow(points, color, dashed=False):
    """A polyline from the first point to the last, with an arrowhead at the end."""
    (x1, y1), (x2, y2) = points[-2], points[-1]
    length = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    pts = list(points[:-1]) + [(x2 - ux * 8, y2 - uy * 8)]
    d = "M" + " L".join(f"{a:.1f} {b:.1f}" for a, b in pts)
    dash = ' stroke-dasharray="5 5"' if dashed else ""
    bx, by, nx, ny = x2 - ux * 9, y2 - uy * 9, -uy * 4.5, ux * 4.5
    return (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.5" stroke-linecap="round"{dash}/>'
            f'<path d="M{x2:.1f} {y2:.1f} L{bx + nx:.1f} {by + ny:.1f} L{bx - nx:.1f} {by - ny:.1f} Z" fill="{color}"/>')


def lane(P, x1, x2, y, waiting=False):
    """One fiber's lane in a timeline: solid blue while it runs, dashed amber while it waits."""
    c = P["amber"] if waiting else P["blue"]
    dash = ' stroke-dasharray="6 6"' if waiting else ""
    return (f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="{c}" stroke-width="2.5" '
            f'stroke-linecap="round"{dash}/>')


def time_axis(P, x1, x2, y):
    return arrow([(x1, y), (x2, y)], P["arrow"]) + text(x2, y + 18, "time", P["muted"], size=12.5, anchor="end")


def footnotes(P, y, notes):
    """Up to three one-line notes under the picture: edge cases go here, not into branches."""
    assert len(notes) <= 3, "at most 3 footnotes"
    return "".join(text(16, y + 22 * i, n, P["muted"], size=13) for i, n in enumerate(notes))


def svg(P, width, height, title, desc, body):
    defs = ""
    if P["shadow"]:
        defs = ('<defs><filter id="shadow" x="-5%" y="-10%" width="110%" height="140%">'
                '<feDropShadow dx="0" dy="1" stdDeviation="1.5" flood-color="#000000" flood-opacity="0.06"/>'
                '</filter></defs>\n')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">\n'
            f'<title id="title">{esc(title)}</title>\n<desc id="desc">{esc(desc)}</desc>\n{defs}'
            f'<g font-family="{SANS}" font-size="14" fill="{P["text"]}">\n{body}\n</g>\n</svg>\n')


# ------------------------------------------------------------------ the diagrams: replace these


def promise_states(P):
    """A 2-state machine: 2 boxes, 1 arrow, 3 footnotes. Returns (width, height, body)."""
    w = 760
    body = ""
    body += card(P, 40, 40, 250, 76, role="amber", dashed=True)
    body += text(165, 70, "not completed", P["text"], anchor="middle", weight="600")
    body += text(165, 94, "`await` waits", P["muted"], size=13, anchor="middle")
    body += card(P, 470, 40, 250, 76, role="green")
    body += text(595, 70, "completed", P["text"], anchor="middle", weight="600")
    body += text(595, 94, "`await` returns at once", P["muted"], size=13, anchor="middle")
    body += arrow([(290, 78), (470, 78)], P["green"])
    body += text(380, 66, "`succeed` / `fail`", P["text"], size=13, anchor="middle")
    body += footnotes(P, 160, [
        "Every fiber waiting in `await` goes on when the Promise completes.",
        "A second `succeed` or `fail` returns `false`, and the Promise keeps its first value.",
        "`poll` never waits: it returns `None` while the Promise is not completed.",
    ])
    return w, 160 + 22 * 2 + 20, body


# name -> (function, <title>: one line, <desc>: full sentences, also the page's alt text)
DIAGRAMS = {
    "promise-states": (
        promise_states,
        "A Promise is either not completed or completed, and it is completed only once",
        "A Promise starts not completed: await waits. succeed or fail completes it, and every fiber "
        "waiting in await goes on; await on a completed Promise returns at once. A second succeed or "
        "fail returns false, and the Promise keeps its first value. poll never waits: it returns None "
        "while the Promise is not completed.",
    ),
}


# ------------------------------------------------------------------ checks: keep these


def check(path):
    """XML parses, width within the cap and equal to the viewBox, title and desc present, no text
    running off the canvas (estimated: 0.6 em per character), no stray backticks."""
    problems = []
    root = ET.parse(path).getroot()
    ns = "{http://www.w3.org/2000/svg}"
    width = float(root.get("width"))
    vb = [float(v) for v in root.get("viewBox").split()]
    if width > MAX_W:
        problems.append(f"width {width} > {MAX_W}")
    if vb[2] != width:
        problems.append("viewBox width differs from width")
    if root.find(ns + "title") is None or root.find(ns + "desc") is None:
        problems.append("missing <title> or <desc>")
    for t in root.iter(ns + "text"):
        s = "".join(t.itertext())
        if "`" in s or "**" in s:
            problems.append(f"markup left in text: {s!r}")
        size = float(t.get("font-size", 14))
        est = 0.6 * size * len(s)
        x = float(t.get("x"))
        left = {"start": x, "middle": x - est / 2, "end": x - est}[t.get("text-anchor", "start")]
        if left < 0 or left + est > vb[2]:
            problems.append(f"text may run off the canvas: {s!r}")
    print(f"CHECK {os.path.basename(path)}: " + ("ok" if not problems else "; ".join(problems)))
    return not problems


def main():
    global SITE
    if len(sys.argv) < 3 or sys.argv[2] not in SITES:
        sys.exit("usage: svg_pair.py <out-dir> <zio|zio-http|zio-blocks> [name ...]")
    out, SITE = sys.argv[1], SITES[sys.argv[2]]
    os.makedirs(out, exist_ok=True)
    ok = True
    for name in sys.argv[3:] or list(DIAGRAMS):
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name):
            sys.exit(f"{name}: use lowercase words joined by hyphens, e.g. promise-states")
        fn, title, desc = DIAGRAMS[name]
        for P in ({**LIGHT, **SITE["light"]}, {**DARK, **SITE["dark"]}):
            w, h, body = fn(P)
            path = os.path.join(out, f"{name}-{P['name']}.svg")
            with open(path, "w") as f:
                f.write(svg(P, w, int(h), title, desc, body))
            ok &= check(path)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
