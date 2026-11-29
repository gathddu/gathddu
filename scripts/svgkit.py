from __future__ import annotations

import functools
import os
import unicodedata
from xml.sax.saxutils import escape as _esc

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, "fonts")

# palette
PAL = {
    "bg": "#0d0d0d", "panel": "#111111", "hover": "#1a1a1a",
    "border": "#2a2a2a", "border2": "#3d3d3d",
    "text": "#c8c8c8", "dim": "#666666", "bright": "#e8e8e8",
    "accent": "#00ff99", "accent_dim": "#00cc77", "accent_dark": "#003322",
    "red": "#ff4444", "yellow": "#ffcc00", "blue": "#4488ff",
}
PAL_LIGHT = {
    "bg": "#f3f1ec", "panel": "#ebe8e1", "hover": "#e2dfd6",
    "border": "#d6d2c8", "border2": "#bdb8ac",
    "text": "#2b2b2b", "dim": "#8a8780", "bright": "#0d0d0d",
    "accent": "#00995c", "accent_dim": "#00804d", "accent_dark": "#cfeee0",
    "red": "#d63333", "yellow": "#b38f00", "blue": "#2f6fe0",
}

def css_vars(dark: dict = PAL, light: dict | None = PAL_LIGHT, selector: str = "svg") -> str:
    # CSS variables, light override if `light` is given
    def block(p):
        return ";".join(f"--{k.replace('_', '-')}:{v}" for k, v in p.items())
    css = f"{selector}{{{block(dark)}}}"
    if light:
        css += f"@media (prefers-color-scheme: light){{{selector}{{{block(light)}}}}}"
    return css

def esc(s: str) -> str:
    return _esc(str(s), {'"': "&quot;"})

# fonts
# name: (path, ttc index, default variation dict)
FONTS = {
    "mono": (f"{FONT_DIR}/IBMPlexMono-Regular.ttf", 0, None),
    "mono-bold": (f"{FONT_DIR}/IBMPlexMono-Bold.ttf", 0, None),
    "mono-italic": (f"{FONT_DIR}/IBMPlexMono-Italic.ttf", 0, None),
    "jp": (f"{FONT_DIR}/NotoSansJP.ttf", 0, {"wght": 400}),
    "noto-mono": (f"{FONT_DIR}/NotoSansMono-Regular.ttf", 0, None),
    "noto-math": (f"{FONT_DIR}/NotoSansMath-Regular.ttf", 0, None),
    "noto-georgian": (f"{FONT_DIR}/NotoSansGeorgian-Regular.ttf", 0, None),
    "noto-guj": (f"{FONT_DIR}/NotoSansGujarati-Regular.ttf", 0, None),
}
# fallbacks for kaomoji and symbols, the first font that has the character wins
SYMBOL_FALLBACK = ["noto-mono", "noto-math", "noto-georgian", "noto-guj", "jp"]
CHAINS = {
    "kao": ["noto-mono"],
}

class _Face:
    def __init__(self, name):
        path, idx, var = FONTS[name]
        self.name = name
        self.tt = TTFont(path, fontNumber=idx, lazy=False)
        self.upem = self.tt["head"].unitsPerEm
        self.cmap = self.tt.getBestCmap() or {}
        self.var = var
        blob = hb.Blob.from_file_path(path)
        face = hb.Face(blob, idx)
        self.hb = hb.Font(face)
        if var and "fvar" in self.tt:
            axes = {a.axisTag for a in self.tt["fvar"].axes}
            loc = {k: v for k, v in var.items() if k in axes}
            self.hb.set_variations(loc)
            self.gs = self.tt.getGlyphSet(location=loc)
        else:
            self.gs = self.tt.getGlyphSet()
        self.order = self.tt.getGlyphOrder()

@functools.lru_cache(maxsize=None)
def face(name: str) -> _Face:
    return _Face(name)

def _chain(font):
    if isinstance(font, (list, tuple)):
        base = list(font)
    elif font in CHAINS:
        base = CHAINS[font]
    else:
        base = [font]
    return base + [f for f in SYMBOL_FALLBACK if f not in base]

def _runs(text, chain):
    runs = []  # [font, text]
    for ch in text:
        cat = unicodedata.category(ch)
        sticky = cat.startswith("M") or ch in "\u200c\u200d\ufe0f\ufe0e"
        if sticky and runs:
            runs[-1][1] += ch
            continue
        pick = None
        for name in chain:
            if ord(ch) in face(name).cmap:
                pick = name
                break
        pick = pick or chain[0]
        if runs and runs[-1][0] == pick:
            runs[-1][1] += ch
        else:
            runs.append([pick, ch])
    return runs

def _fmt(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s

def _shape(text, font="mono", size=16.0, tracking=0.0, features=None):
    chain = _chain(font)
    items, pen, offset = [], 0.0, 0
    for fname, run in _runs(text, chain):
        f = face(fname)
        s = size / f.upem
        buf = hb.Buffer()
        buf.add_str(run)
        buf.guess_segment_properties()
        hb.shape(f.hb, buf, features or {"kern": True, "liga": True})
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            adv = pos.x_advance * s
            items.append({"font": fname, "glyph": f.order[info.codepoint], "s": s,
                          "ox": pen + pos.x_offset * s, "oy": -pos.y_offset * s,
                          "x": pen, "adv": adv, "cluster": offset + info.cluster})
            pen += adv + (tracking if adv else 0)
        offset += len(run)
    width = pen - (tracking if items else 0)
    return items, width

def _draw(it, dx, dy):
    f = face(it["font"])
    pen_svg = SVGPathPen(f.gs, ntos=_fmt)
    s = it["s"]
    f.gs[it["glyph"]].draw(TransformPen(pen_svg, (s, 0, 0, -s, dx + it["ox"], dy + it["oy"])))
    return pen_svg.getCommands()

def text_glyphs(text, font="mono", size=16.0, tracking=0.0, x=0.0, y=0.0, anchor="start", features=None):
    # return (glyphs, width)
    # glyphs: [{'d': path, 'x': abs pen x, 'adv': px, 'cluster': idx, 'font': name}]
    # each glyph path is already positioned at absolute coordinates, baseline y
    items, width = _shape(text, font, size, tracking, features)
    if anchor == "middle":
        x -= width / 2
    elif anchor == "end":
        x -= width
    out = []
    for it in items:
        out.append({"d": _draw(it, x, y), "x": x + it["x"], "adv": it["adv"],
                    "cluster": it["cluster"], "font": it["font"]})
    return out, width

def text_path(text, x=0.0, y=0.0, font="mono", size=16.0, anchor="start", tracking=0.0):
    # `d` for the whole string, baseline at y
    # anchor: start|middle|end
    # returns (d, width)
    glyphs, width = text_glyphs(text, font, size, tracking, x, y, anchor)
    return "".join(g["d"] for g in glyphs if g["d"]), width

# persona
KAOMOJI = {
    "happy": "₍^ >⩊< ^₎Ⳋ",
    "sleepy": "(˘ᵕ˘)ᶻz",
    "sad": "(｡•́︿•̀｡)",
    "busy": "૮ ˶ᵔ ᵕ ᵔ˶ ა",
}

def svg_doc(w, h, body, css="", defs="", title="", desc="", extra_attrs=""):
    t = f"<title>{esc(title)}</title>" if title else ""
    dsc = f"<desc>{esc(desc)}</desc>" if desc else ""
    style = f"<style>{css}</style>" if css else ""
    d = f"<defs>{defs}</defs>" if defs else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" {extra_attrs}>'
            f"{t}{dsc}{style}{d}{body}</svg>")


def write(path, content):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w") as f:
        f.write(content)
    return path