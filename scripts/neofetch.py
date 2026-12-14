#!/usr/bin/env python3
"""Generate the neofetch-style profile card (assets/neofetch.svg) for the GitHub README."""

import datetime as dt
import json
import os
import sys
import urllib.request
from html import escape
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parent.parent
USERNAME = os.environ.get("NEOFETCH_USER", "hardychen-19")
PORTRAIT = ROOT / "assets" / "neofetch-portrait.png"
OUTPUT = ROOT / "assets" / "neofetch.svg"

MOTTO = "EXPLORE THE UNKNOWN · BUILD REAL PRODUCTS · HARDY CHEN · "
TYPED = 'echo "explore the unknown, ship real things"'
SIGNATURE = "HARDY"

# Portrait crop box on the source image (left, top, right, bottom) and text grid size.
CROP = (140, 40, 410, 390)
COLS, ROWS = 74, 52
ART_FONT, ART_LINE, ART_X, ART_W = 8.4, 9.0, 22, 380
TONES = ["#1c2128", "#2d333b", "#636e7b", "#adbac7", "#e6edf3", "#ffffff"]

INFO_FONT, INFO_LINE, INFO_COLS, INFO_X = 15, 19.6, 52, 400
CHAR_W = INFO_FONT * 0.602
CARD_W, CARD_H = 985, 560

COLORS = {
    "bg": "#0d1117", "border": "#30363d", "text": "#c9d1d9",
    "key": "#ffa657", "value": "#a5d6ff", "dots": "#484f58", "sig": "#2d333b",
}

PROFILE = [
    ("{user}@github", [
        ("Name", "{name}"),
        ("Role", "Junior CS Student"),
        ("Focus", "AI Apps & Product Building"),
        ("Created", "{created}"),
        ("Uptime", "{uptime}"),
    ]),
    (None, [
        ("Languages", "{languages}"),
        ("IDE", "Cursor, VSCode"),
        ("OS", "macOS"),
    ]),
    ("- Projects", [
        ("Hardy Tasks", "Mac tasks & calendar widgets"),
        ("Hardy Skill", "Modular AI skill toolkit"),
    ]),
    ("- Contact", [
        ("GitHub", "github.com/{user}"),
        ("Collab", "Open an issue to say hi"),
    ]),
]

STATS = [
    (("Repos", "repos"), ("Stars", "stars")),
    (("Following", "following"), ("Followers", "followers")),
    (("Commits", "commits"), ("Forks", "forks")),
    (("Issues", "issues"), ("PRs", "prs")),
]


def graphql(query, variables, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "neofetch-card"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = json.load(resp)
    if "errors" in body:
        raise RuntimeError(body["errors"])
    return body["data"]


def fetch_stats(token):
    user = graphql(
        """
        query($login: String!) {
          user(login: $login) {
            name createdAt
            followers { totalCount }
            following { totalCount }
            issues { totalCount }
            pullRequests { totalCount }
            contributionsCollection { contributionYears }
            repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
              totalCount
              nodes {
                stargazerCount forkCount
                languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
                  edges { size node { name } }
                }
              }
            }
          }
        }
        """,
        {"login": USERNAME},
        token,
    )["user"]

    commits = 0
    for year in user["contributionsCollection"]["contributionYears"]:
        data = graphql(
            """
            query($login: String!, $from: DateTime!, $to: DateTime!) {
              user(login: $login) {
                contributionsCollection(from: $from, to: $to) {
                  totalCommitContributions restrictedContributionsCount
                }
              }
            }
            """,
            {"login": USERNAME, "from": f"{year}-01-01T00:00:00Z", "to": f"{year}-12-31T23:59:59Z"},
            token,
        )["user"]["contributionsCollection"]
        commits += data["totalCommitContributions"] + data["restrictedContributionsCount"]

    repos = user["repositories"]["nodes"]
    lang_bytes = {}
    for repo in repos:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            lang_bytes[name] = lang_bytes.get(name, 0) + edge["size"]
    languages = sorted(lang_bytes, key=lang_bytes.get, reverse=True)[:3]

    created = dt.datetime.fromisoformat(user["createdAt"].replace("Z", "+00:00")).date()
    return {
        "user": USERNAME,
        "name": user["name"] or USERNAME,
        "created": created.isoformat(),
        "uptime": uptime(created, dt.date.today()),
        "languages": ", ".join(languages),
        "repos": user["repositories"]["totalCount"],
        "stars": sum(r["stargazerCount"] for r in repos),
        "forks": sum(r["forkCount"] for r in repos),
        "followers": user["followers"]["totalCount"],
        "following": user["following"]["totalCount"],
        "issues": user["issues"]["totalCount"],
        "prs": user["pullRequests"]["totalCount"],
        "commits": commits,
    }


def uptime(start, today):
    months = (today.year - start.year) * 12 + today.month - start.month
    if today.day < start.day:
        months -= 1
    anchor_month = start.month + months
    anchor = dt.date(start.year + (anchor_month - 1) // 12, (anchor_month - 1) % 12 + 1, min(start.day, 28))
    days = (today - anchor).days
    years, months = divmod(months, 12)
    parts = [f"{years} year{'s' if years != 1 else ''}"] if years else []
    parts.append(f"{months} month{'s' if months != 1 else ''}")
    parts.append(f"{days} day{'s' if days != 1 else ''}")
    return ", ".join(parts)


def mix(c, target, t):
    return tuple(round(a + (b - a) * t) for a, b in zip(c, target))


def gradient(stops, t):
    stops = [tuple(int(s[i:i + 2], 16) for i in (1, 3, 5)) for s in stops]
    t = max(0.0, min(1.0, t)) * (len(stops) - 1)
    i = min(int(t), len(stops) - 2)
    return mix(stops[i], stops[i + 1], t - i)


def portrait_cells():
    """Return a ROWS x COLS grid of (tone, rim) in 0..1, or None for background cells."""
    img = Image.open(PORTRAIT).convert("RGBA").crop(CROP)
    alpha = img.getchannel("A")
    subject = alpha.point(lambda a: 255 if a > 128 else 0)

    gray = ImageOps.equalize(img.convert("L"), mask=subject)
    w, h = gray.size
    key_light = ImageOps.invert(Image.linear_gradient("L").rotate(-50).resize((w, h)))
    gray = ImageChops.multiply(gray, key_light.point(lambda v: int(170 + v * 85 / 255)))
    gray = ImageOps.autocontrast(gray, cutoff=1, mask=subject)

    inner = subject.filter(ImageFilter.MinFilter(9))
    rim = ImageChops.subtract(subject, inner).filter(ImageFilter.GaussianBlur(3))

    size = (COLS, ROWS)
    gray, alpha, rim = (im.resize(size, Image.LANCZOS) for im in (gray, alpha, rim))
    return [
        [
            (gray.getpixel((x, y)) / 255, rim.getpixel((x, y)) / 255 * (0.3 + 0.7 * x / COLS))
            if alpha.getpixel((x, y)) > 110 else None
            for x in range(COLS)
        ]
        for y in range(ROWS)
    ]


def portrait_text(cells):
    top = (CARD_H - ROWS * ART_LINE) / 2 + ART_LINE * 0.8
    rows, k = [], 0
    for y, row in enumerate(cells):
        spans = []
        for cell in row:
            if cell is None:
                spans.append(" ")
                continue
            tone, rim = cell
            color = gradient(TONES, tone ** 1.3)
            if rim > 0.15:
                color = mix(color, (255, 255, 255), min(1.0, rim * 1.2))
            spans.append(f'<tspan fill="#{color[0]:02x}{color[1]:02x}{color[2]:02x}">{escape(MOTTO[k % len(MOTTO)])}</tspan>')
            k += 1
        rows.append(f'<tspan x="{ART_X}" y="{top + y * ART_LINE:.1f}">{"".join(spans)}</tspan>')
    return "".join(rows)


def field_line(key, value):
    value = str(value)
    dots = INFO_COLS - len(key) - len(value) - 4
    return [("dots", ". "), ("key", key), ("text", ":"), ("dots", " " + "." * max(dots, 1) + " "), ("value", value)]


def title_line(title):
    return [("text", title), ("dots", " " + "-" * max(INFO_COLS - len(title) - 1, 3))]


def stat_line(left, right, data):
    lk, lv = left[0], f"{data[left[1]]:,}"
    rk, rv = right[0], f"{data[right[1]]:,}"
    left_width = 29
    ld = left_width - len(lk) - len(lv) - 4
    rd = INFO_COLS - left_width - 3 - len(rk) - len(rv) - 2
    return [
        ("dots", ". "), ("key", lk), ("text", ":"), ("dots", " " + "." * ld + " "), ("value", lv),
        ("text", " | "), ("key", rk), ("text", ":"), ("dots", " " + "." * rd + " "), ("value", rv),
    ]


def info_lines(data):
    lines = []
    for title, fields in PROFILE:
        if lines:
            lines.append([("dots", ".")])
        if title:
            lines.append(title_line(title.format(**data)))
        for key, value in fields:
            lines.append(field_line(key, value.format(**data)))
    lines.append([("dots", ".")])
    lines.append(title_line("- GitHub Stats"))
    for left, right in STATS:
        lines.append(stat_line(left, right, data))
    return lines


def render(cells, data):
    c = COLORS
    lines = info_lines(data)
    top = (CARD_H - (len(lines) + 1) * INFO_LINE) / 2 + INFO_LINE * 0.75
    info = "".join(
        f'<tspan x="{INFO_X}" y="{top + i * INFO_LINE:.1f}">'
        + "".join(f'<tspan class="{cls}">{escape(text)}</tspan>' for cls, text in parts)
        + "</tspan>"
        for i, parts in enumerate(lines)
    )
    typed_y = top + len(lines) * INFO_LINE
    typed_x = INFO_X + 2 * CHAR_W
    art = portrait_text(cells)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{CARD_W}" height="{CARD_H}" viewBox="0 0 {CARD_W} {CARD_H}">
<defs>
<filter id="glow" x="-10%" y="-10%" width="120%" height="120%">
<feGaussianBlur in="SourceGraphic" stdDeviation="1.1" result="b1"/>
<feGaussianBlur in="SourceGraphic" stdDeviation="3.6" result="b2"/>
<feMerge><feMergeNode in="b2"/><feMergeNode in="b1"/><feMergeNode in="SourceGraphic"/></feMerge>
</filter>
<linearGradient id="shine" x1="0" y1="0" x2="1" y2="0">
<stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset="0.5" stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity="0"/>
</linearGradient>
<mask id="shine-mask" maskUnits="userSpaceOnUse" x="0" y="0" width="{ART_W}" height="{CARD_H}">
<rect class="shine" x="-170" y="-200" width="110" height="{CARD_H + 400}" fill="url(#shine)" transform="rotate(18 {ART_W / 2} {CARD_H / 2})"/>
</mask>
<clipPath id="art-area"><rect x="1" y="1" width="{ART_W}" height="{CARD_H - 2}" rx="13"/></clipPath>
<clipPath id="typing"><rect class="typing" x="{typed_x:.1f}" y="{typed_y - 18:.1f}" width="{(len(TYPED) + 2) * CHAR_W:.1f}" height="24"/></clipPath>
</defs>
<style>
text {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; white-space: pre; }}
.art {{ font-size: {ART_FONT}px; font-weight: 700; }}
.lit tspan {{ fill: #ffffff !important; }}
.info {{ font-size: {INFO_FONT}px; fill: {c["text"]}; }}
.key {{ fill: {c["key"]}; }} .value {{ fill: {c["value"]}; }} .dots {{ fill: {c["dots"]}; }} .text {{ fill: {c["text"]}; }}
.sig {{ font-family: "Helvetica Neue", Arial, sans-serif; font-weight: 900; font-size: 128px; letter-spacing: 6px; fill: none; stroke: {c["sig"]}; stroke-width: 1.2; }}
.shine {{ animation: shine 7s cubic-bezier(.5, 0, .3, 1) infinite; }}
@keyframes shine {{ 0% {{ transform: translateX(0); }} 40%, 100% {{ transform: translateX({ART_W + 380}px); }} }}
.typing {{ transform-box: fill-box; transform-origin: left; animation: typing 9s steps({len(TYPED)}, end) infinite; }}
@keyframes typing {{ 0% {{ transform: scaleX(0); }} 45%, 100% {{ transform: scaleX(1); }} }}
.cursor {{ animation: cursor 9s linear infinite, blink 1s steps(1) infinite; }}
@keyframes cursor {{ 0% {{ transform: translateX(0); }} 45%, 100% {{ transform: translateX({len(TYPED) * CHAR_W:.1f}px); }} }}
@keyframes blink {{ 50% {{ opacity: 0; }} }}
</style>
<rect x="0.5" y="0.5" width="{CARD_W - 1}" height="{CARD_H - 1}" rx="14" fill="{c["bg"]}" stroke="{c["border"]}"/>
<g clip-path="url(#art-area)">
<text class="sig" transform="translate(70 {CARD_H - 24}) rotate(-90)">{SIGNATURE}</text>
<text class="art" filter="url(#glow)">{art}</text>
<g mask="url(#shine-mask)"><text class="art lit" filter="url(#glow)">{art}</text></g>
</g>
<text class="info">{info}</text>
<text class="info"><tspan x="{INFO_X}" y="{typed_y:.1f}" class="key">$ </tspan></text>
<g clip-path="url(#typing)"><text class="info"><tspan x="{typed_x:.1f}" y="{typed_y:.1f}" class="value">{escape(TYPED)}</tspan></text></g>
<text class="info cursor"><tspan x="{typed_x:.1f}" y="{typed_y:.1f}" class="text">█</tspan></text>
</svg>
"""


def main():
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("GITHUB_TOKEN is required")
    OUTPUT.write_text(render(portrait_cells(), fetch_stats(token)), encoding="utf-8")


if __name__ == "__main__":
    main()
