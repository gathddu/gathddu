#!/usr/bin/env python3

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from svgkit import KAOMOJI, css_vars, svg_doc, text_path, write

W, H = 840, 220
MOODS = {
    "happy": {"face": KAOMOJI["happy"], "color": "#00ff99", "light": "#00995c"},
    "busy": {"face": KAOMOJI["busy"], "color": "#7dffb6", "light": "#138d58"},
    "sleepy": {"face": KAOMOJI["sleepy"], "color": "#b3f7d1", "light": "#3f9f75"},
    "sad": {"face": KAOMOJI["sad"], "color": "#8bd9ba", "light": "#3e8f72"},
}

def read_json(data_dir: Path, name: str):
    with open(data_dir / f"{name}.json", encoding="utf-8") as fh:
        return json.load(fh)

def parse_date(value: str) -> dt.date:
    return dt.date.fromisoformat(value[:10])

def day_phrase(days: int) -> str:
    if days <= 0:
        return "today"
    return f"{days} day" if days == 1 else f"{days} days"

def longest_streak(rows) -> int:
    best = current = 0
    for row in sorted(rows, key=lambda r: r["date"]):
        if int(row.get("count", 0)) > 0:
            current += 1
            best = max(best, current)
        else:
            current = 0
    return best

def github_facts(data_dir: Path) -> dict:
    contributions = read_json(data_dir, "contributions")
    repos = read_json(data_dir, "repos")

    as_of = max(parse_date(row["date"]) for row in contributions)
    active = [row for row in contributions if int(row.get("count", 0)) > 0]
    last = max(parse_date(row["date"]) for row in active) if active else as_of
    quiet_days = max(0, (as_of - last).days)
    if quiet_days == 0:
        mood = "happy"
    elif quiet_days <= 3:
        mood = "busy"
    elif quiet_days <= 14:
        mood = "sleepy"
    else:
        mood = "sad"

    total_year = sum(int(row.get("count", 0)) for row in contributions
                     if parse_date(row["date"]).year == as_of.year)
    newest = sorted(
        (repo for repo in repos if repo.get("name") and repo.get("pushed_at")),
        key=lambda repo: repo["pushed_at"],
        reverse=True,
    )[0] if repos else {"name": "a repo", "pushed_at": as_of.isoformat()}
    repo_day = max(0, (as_of - parse_date(newest["pushed_at"])).days)

    return {
        "as_of": as_of,
        "mood": mood,
        "quiet_days": quiet_days,
        "total_year": total_year,
        "streak": longest_streak(contributions),
        "repo": newest.get("name", "a repo"),
        "repo_days": repo_day,
    }

def path_text(text: str, x: float, y: float, *, font="mono", size=14.0,
              anchor="start", fill="var(--text)", tracking=0.0, cls="") -> str:
    d, _ = text_path(text, x=x, y=y, font=font, size=size, anchor=anchor, tracking=tracking)
    klass = f' class="{cls}"' if cls else ""
    return f'<path d="{d}" fill="{fill}"{klass}/>'

def make_lines(facts: dict) -> list[str]:
    if facts["mood"] == "sad":
        first = f"she hasn't committed in {facts['quiet_days']} days. she's probably fine."
    else:
        first = (f"pssst. {facts['repo']} was pushed today." if facts['repo_days'] <= 0
                 else f"pssst. {facts['repo']} was pushed {day_phrase(facts['repo_days'])} ago.")
    return [
        first,
        f"{facts['total_year']} contributions this year.",
        f"longest streak: {facts['streak']} days.",
        "craving salt & vinegar crisps.",
    ]

BODY_R = 24.0

def face_path(face: str) -> str:
    # kaomoji outline, scaled and centred
    d, _ = text_path(face, x=0, y=0, font="kao", size=19.0, anchor="middle")
    points, cmd, nums, last = [], "", [], (0.0, 0.0)
    for tok in re.findall(r"[MLHVQCZ]|-?\d*\.?\d+(?:e-?\d+)?", d) + ["Z"]:
        if tok.isalpha():
            if cmd == "H":
                points += [(x, last[1]) for x in nums]
            elif cmd == "V":
                points += [(last[0], y) for y in nums]
            elif cmd:
                points += list(zip(nums[0::2], nums[1::2]))
            if points:
                last = points[-1]
            cmd, nums = tok, []
        else:
            nums.append(float(tok))
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    reach = max(math.hypot(x - cx, y - cy) for x, y in points)
    k = (BODY_R - 3.0) / reach
    return (f'<path d="{d}" fill="var(--bg)" '
            f'transform="scale({k:.4f}) translate({-cx:.2f} {-cy:.2f})"/>')

def make_svg(facts: dict, mood: str) -> str:
    state = MOODS[mood]
    lines = make_lines(facts)
    face = face_path(state["face"])

    line_paths = []
    clip_defs = []
    for idx, line in enumerate(lines):
        line_d, _ = text_path(line, x=348, y=119, font="mono", size=13.4)
        clip_id = f"line-clip-{idx}"
        clip_defs.append(
            f'<clipPath id="{clip_id}"><rect x="345" y="75" width="460" height="61"/></clipPath>'
        )
        prompt_d, _ = text_path(">", x=326, y=119, font="mono-bold", size=14)
        line_paths.append(
            f'<g class="message message-{idx}">'
            f'<path d="{prompt_d}" fill="var(--mood)"/>'
            f'<g clip-path="url(#{clip_id})">'
            f'<path d="{line_d}" fill="var(--bright)"/>'
            '</g>'
            '</g>'
        )

    particles = []
    particle_xy = [(62, 132), (80, 106), (100, 152), (206, 104), (228, 128),
                   (248, 154), (84, 170), (222, 170), (262, 112)]
    for idx, (x, y) in enumerate(particle_xy):
        particles.append(
            f'<circle class="particle p{idx}" cx="{x}" cy="{y}" r="{1.1 if idx % 3 else 1.7}"/>'
        )

    css = css_vars() + f"svg{{--mood:{state['color']};--mood-light:{state['light']}}}"
    css += f"@media (prefers-color-scheme: light){{svg{{--mood:{state['light']}}}}}"
    css += """
@keyframes hover {
  0% { transform:translate(4px,-7px); }
  16% { transform:translate(3px,-8px); }
  46% { transform:translate(0px,1px); }
  76% { transform:translate(-2px,2px); }
  92% { transform:translate(0px,0px); }
  100% { transform:translate(4px,-7px); }
}
@keyframes drift {
  0%,100% { transform:translate(-8px,0px); }
  33% { transform:translate(7px,-3px); }
  66% { transform:translate(2px,2px); }
}
@keyframes wingbeat {
  0%,100% { transform:rotate(-6deg) scaleY(.9); opacity:.26; }
  50% { transform:rotate(-1deg) scaleY(1.04); opacity:.52; }
}
@keyframes wingbeatRight {
  0%,100% { transform:rotate(6deg) scaleY(.9); opacity:.26; }
  50% { transform:rotate(1deg) scaleY(1.04); opacity:.52; }
}
@keyframes breathe {
  0%,100% { opacity:.44; transform:scale(.94); }
  50% { opacity:.78; transform:scale(1.05); }
}
@keyframes twinkle {
  0%,100% { opacity:.08; transform:scale(.65); }
  45% { opacity:.56; transform:scale(1); }
  62% { opacity:.2; transform:scale(.8); }
}
@keyframes scrollMessage {
  0%,18% { opacity:1; transform:translateY(0px); }
  22% { opacity:.72; transform:translateY(-8px); }
  25% { opacity:.34; transform:translateY(-18px); }
  45%,48% { opacity:.34; transform:translateY(-18px); }
  50% { opacity:.17; transform:translateY(-36px); }
  70%,73% { opacity:.17; transform:translateY(-36px); }
  75%,100% { opacity:0; transform:translateY(-54px); }
}
@keyframes caretBlink {
  0%,42% { opacity:.75; }
  43%,100% { opacity:.12; }
}
.hover { animation:hover 4s ease-in-out infinite; }
.drift { animation:drift 13s ease-in-out infinite; }
.wing { transform-box:fill-box; }
.wing-left { animation:wingbeat 2.2s ease-in-out infinite; transform-origin:100% 100%; }
.wing-right { animation:wingbeatRight 2.2s ease-in-out infinite; transform-origin:0% 100%; }
.halo { animation:breathe 3.4s ease-in-out infinite; transform-box:fill-box; transform-origin:center; }
.particle { fill:var(--mood); animation:twinkle 3.6s ease-in-out infinite; transform-box:fill-box; transform-origin:center; }
.p1 { animation-delay:-.45s; } .p2 { animation-delay:-1.1s; } .p3 { animation-delay:-1.8s; }
.p4 { animation-delay:-2.35s; } .p5 { animation-delay:-.9s; } .p6 { animation-delay:-2.8s; }
.p7 { animation-delay:-1.4s; } .p8 { animation-delay:-3.1s; }
.message { opacity:0; animation:scrollMessage 16s ease-in-out infinite; animation-fill-mode:both; transform-box:fill-box; transform-origin:center; }
.message-1 { animation-delay:-12s; } .message-2 { animation-delay:-8s; } .message-3 { animation-delay:-4s; }
.caret { animation:caretBlink 1s steps(2,end) infinite; }
@media (prefers-reduced-motion: reduce) {
  * { animation:none!important; }
  .message { opacity:0; }
  .message-0 { opacity:1; }
}
"""

    defs = "".join(clip_defs)
    defs += f"""
<radialGradient id="halo" cx="50%" cy="50%" r="50%">
  <stop offset="0" style="stop-color:var(--mood)" stop-opacity=".42"/>
  <stop offset=".52" style="stop-color:var(--mood)" stop-opacity=".14"/>
  <stop offset="1" style="stop-color:var(--mood)" stop-opacity="0"/>
</radialGradient>
<filter id="soft-glow" x="-80%" y="-80%" width="260%" height="260%" color-interpolation-filters="sRGB">
  <feGaussianBlur stdDeviation="5.5" result="blur"/>
  <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
</filter>
<filter id="wing-glow" x="-100%" y="-100%" width="300%" height="300%" color-interpolation-filters="sRGB">
  <feGaussianBlur stdDeviation="3.2" result="blur"/>
  <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
</filter>
<filter id="line-glow" x="-30%" y="-100%" width="160%" height="300%" color-interpolation-filters="sRGB">
  <feGaussianBlur stdDeviation="2.5" result="blur"/>
  <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
</filter>
"""

    body = f"""
<rect x="10" y="10" width="820" height="200" rx="15" fill="var(--bg)" stroke="var(--border)"/>
<rect x="18" y="18" width="804" height="184" rx="11" fill="var(--panel)"/>
<path d="M33 38H270" stroke="var(--border2)" stroke-width="1" opacity=".55"/>
{path_text("// unsolicited advice since 1998", 34, 34, font="mono-bold", size=10.5, fill="var(--dim)", tracking=.2)}
{path_text("navi", 34, 59, font="mono-bold", size=19, fill="var(--bright)")}
{path_text("present, not productive", 34, 76, font="mono-italic", size=10.5, fill="var(--dim)")}
<line x1="288" y1="32" x2="288" y2="188" stroke="var(--border)"/>

<!-- the floor is intentionally almost a baseline, not a fantasy ornament -->
<path d="M45 181.5H265" stroke="var(--border2)" stroke-width="1"/>
<path d="M76 181.5H237" stroke="var(--mood)" stroke-width="1.5" opacity=".32" filter="url(#line-glow)"/>
<path d="M89 181.5H223" stroke="var(--mood)" stroke-width="1" stroke-dasharray="1 9" opacity=".72"/>
<path d="M60 160 C92 140 118 168 153 162 C188 156 214 138 250 148" fill="none" stroke="var(--mood)" stroke-width="1" opacity=".12" stroke-dasharray="2 7"/>
{''.join(particles)}
<g transform="translate(153 146) scale(1.15)">
  <g class="drift"><g class="hover">
    <circle class="halo" cx="0" cy="0" r="46" fill="url(#halo)"/>
    <path class="wing wing-left" d="M-10 -3 C-19 -12 -31 -27 -29 -37 C-28 -43 -21 -43 -16 -39 C-7 -32 -6 -17 -10 -3Z" fill="var(--mood)" filter="url(#wing-glow)"/>
    <path class="wing wing-right" d="M10 -3 C19 -12 31 -27 29 -37 C28 -43 21 -43 16 -39 C7 -32 6 -17 10 -3Z" fill="var(--mood)" filter="url(#wing-glow)"/>
    <path d="M-11 -5 C-18 -18 -24 -28 -27 -36 M11 -5 C18 -18 24 -28 27 -36" fill="none" stroke="var(--mood)" stroke-width=".8" opacity=".32"/>
    <circle cx="0" cy="0" r="{BODY_R:g}" fill="var(--mood)" opacity=".96" filter="url(#soft-glow)"/>
    <circle cx="0" cy="0" r="{BODY_R:g}" fill="var(--mood)" opacity=".95"/>
    {face}
  </g></g>
</g>
{path_text("// tiny light, no supervision", 34, 197, font="mono", size=9.2, fill="var(--dim)")}

<rect x="304" y="27" width="505" height="165" rx="11" fill="var(--bg)" stroke="var(--border2)"/>
{path_text("$ navi --status", 326, 51, font="mono-bold", size=12.2, fill="var(--text)")}
{path_text(f"mood: {mood}", 787, 51, font="mono", size=11.2, anchor="end", fill="var(--mood)")}
<line x1="326" y1="66" x2="787" y2="66" stroke="var(--border)"/>
{''.join(line_paths)}
<rect class="caret" x="776" y="104" width="2" height="17" rx="1" fill="var(--mood)"/>
<line x1="326" y1="145" x2="787" y2="145" stroke="var(--border)" opacity=".72"/>
{path_text("update: daily  //  source: github contributions", 326, 169, font="mono", size=10.1, fill="var(--dim)")}
"""
    return svg_doc(
        821, 201, f'<g transform="translate(-9.5 -9.5)">{body}</g>', css=css, defs=defs,
        title="navi — a small luminous companion for gathddu",
        desc="navi hovers and perks up for each GitHub fact.",
    )

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    default_data = os.path.join(HERE, "..", "data")
    ap.add_argument("--data", default=default_data, help="directory containing GitHub JSON data")
    ap.add_argument("--out", default="assets/navi.svg", help="path for the current-mood SVG")
    ap.add_argument("--mood", choices=["auto", *MOODS], default="auto", help="force a mood for previews")
    ap.add_argument("--variants", action="store_true", help="also write navi-{mood}.svg variants")
    args = ap.parse_args()

    facts = github_facts(Path(args.data))
    current = facts["mood"] if args.mood == "auto" else args.mood
    output = Path(args.out)
    write(str(output), make_svg(facts, current))
    if args.variants:
        for mood in MOODS:
            write(str(output.with_name(f"navi-{mood}.svg")), make_svg(facts, mood))
    print(f"wrote {output} ({current}; as of {facts['as_of']})")

if __name__ == "__main__":
    main()