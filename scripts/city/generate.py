#!/usr/bin/env python3

# the svg is self-contained
# run with --at to render a deterministic moment

from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from svgkit import css_vars, svg_doc, text_path, write

WIDTH = 840
HEIGHT = 280
LATITUDE = -15.79
LONGITUDE = -47.88
BRT = timezone(timedelta(hours=-3), name="BRT")
SYNODIC_MONTH = 29.530588853
KNOWN_NEW_MOON = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)

PALETTES = {
    "night": ("#080d21", "#122749", "#30435d", "#c6d0cb"),
    "blue hour": ("#111632", "#39416f", "#775f79", "#f0c39c"),
    "dawn": ("#26365c", "#aa6b78", "#eea06a", "#ffe2a3"),
    "golden hour": ("#3f5773", "#b87963", "#e4a667", "#ffe2a0"),
    "day": ("#4b96bf", "#83c4d7", "#cfe3dc", "#fff0b4"),
    "dusk": ("#3b3158", "#875675", "#db7d6d", "#ffc18a"),
}

WEATHER_LABELS = {
    0: "clear",
    1: "mostly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "rime fog",
    51: "light drizzle",
    53: "drizzle",
    55: "heavy drizzle",
    56: "freezing drizzle",
    57: "freezing drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    66: "freezing rain",
    67: "freezing rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    77: "snow grains",
    80: "showers",
    81: "showers",
    82: "heavy showers",
    85: "snow showers",
    86: "snow showers",
    95: "thunderstorms",
    96: "thunderstorms",
    99: "thunderstorms",
}

def n(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".") or "0"

def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))

def parse_moment(value: str | None) -> datetime:
    if not value:
        return datetime.now(BRT)
    raw = value.strip().replace("Z", "+00:00")
    moment = datetime.fromisoformat(raw)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=BRT)
    return moment.astimezone(BRT)

def solar_position(moment: datetime) -> dict[str, float | str | bool]:
    utc = moment.astimezone(timezone.utc)
    day = utc.timetuple().tm_yday
    fractional_hour = utc.hour + utc.minute / 60 + utc.second / 3600
    gamma = 2 * math.pi / 365 * (day - 1 + (fractional_hour - 12) / 24)
    declination = (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2 * gamma)
        + 0.000907 * math.sin(2 * gamma)
        - 0.002697 * math.cos(3 * gamma)
        + 0.001480 * math.sin(3 * gamma)
    )
    equation = 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2 * gamma)
        - 0.040849 * math.sin(2 * gamma)
    )
    solar_minutes = (fractional_hour * 60 + equation + 4 * LONGITUDE) % 1440
    hour_angle = solar_minutes / 4 - 180
    latitude = math.radians(LATITUDE)
    cosine_zenith = (
        math.sin(latitude) * math.sin(declination)
        + math.cos(latitude) * math.cos(declination) * math.cos(math.radians(hour_angle))
    )
    altitude = 90 - math.degrees(math.acos(clamp(cosine_zenith, -1, 1)))
    morning = hour_angle < 0
    if altitude <= -6:
        phase = "night"
    elif altitude <= -2:
        phase = "blue hour"
    elif altitude < 1:
        phase = "dawn" if morning else "dusk"
    elif altitude < 6:
        phase = "golden hour"
    else:
        phase = "day"
    return {
        "altitude": altitude,
        "hour_angle": hour_angle,
        "solar_minutes": solar_minutes,
        "morning": morning,
        "phase": phase,
    }

def moon_position(moment: datetime) -> dict[str, float | str | bool]:
    # ~lunar age, illumination and position
    # the phase is anchored to a known new moon
    # for position, the moon is treated as moving east ~0.82 hours per solar day with a small declination swing
    # intentionally approximate but visually honest

    utc = moment.astimezone(timezone.utc)
    age = ((utc - KNOWN_NEW_MOON).total_seconds() / 86400) % SYNODIC_MONTH
    fraction = age / SYNODIC_MONTH
    illumination = (1 - math.cos(2 * math.pi * fraction)) / 2
    if illumination < 0.015:
        name = "new moon"
    elif illumination > 0.985:
        name = "full moon"
    elif age < 7.38:
        name = "waxing crescent"
    elif age < 9.23:
        name = "first quarter"
    elif age < 14.77:
        name = "waxing gibbous"
    elif age < 16.62:
        name = "full moon"
    elif age < 22.15:
        name = "waning gibbous"
    elif age < 23.99:
        name = "last quarter"
    else:
        name = "waning crescent"

    solar = solar_position(moment)
    local_solar_hour = float(solar["solar_minutes"]) / 60
    transit_hour = 12 + age * 0.82
    hour_angle = ((local_solar_hour - transit_hour + 12) % 24) - 12
    declination = math.radians(5.1 * math.sin(2 * math.pi * fraction))
    latitude = math.radians(LATITUDE)
    altitude = math.degrees(
        math.asin(
            math.sin(latitude) * math.sin(declination)
            + math.cos(latitude) * math.cos(declination) * math.cos(math.radians(hour_angle * 15))
        )
    )
    # x is a deliberately legible sky-clock projection: east on the left, transit overhead, west on the right
    x = 420 + hour_angle / 12 * 350
    y = 135 - clamp(altitude, -10, 90) * 0.84
    return {
        "age": age,
        "fraction": fraction,
        "illumination": illumination,
        "name": name,
        "altitude": altitude,
        "x": clamp(x, 52, 788),
        "y": clamp(y, 45, 157),
        "visible": altitude > -7,
    }

def fetch_weather() -> dict[str, str | float | int] | None:
    # current weather-ish, a timeout never blocks SVG generation
    if os.environ.get("CITY_NO_WEATHER") == "1":
        return None
    url = (
        "https://api.open-meteo.com/v1/forecast?latitude=-15.79&longitude=-47.88"
        "&current=temperature_2m,weather_code&timezone=America%2FSao_Paulo"
    )
    try:
        request = Request(url, headers={"User-Agent": "gathddu-readme-city/1.0"})
        with urlopen(request, timeout=3.5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        current = payload.get("current", {})
        temperature = current.get("temperature_2m")
        code = int(current.get("weather_code"))
        if temperature is None:
            return None
        return {
            "temperature": float(temperature),
            "code": code,
            "label": WEATHER_LABELS.get(code, "weather, apparently"),
        }
    except Exception:
        return None

def probably(moment: datetime) -> str:
    weekday = moment.weekday() < 5
    hour = moment.hour
    if 1 <= hour < 7:
        options = [
            "asleep. or re-building nixos.",
            "asleep (this is the official answer).",
        ]
    elif weekday and 9 <= hour < 18:
        options = [
            "at work, teaching students about linux.",
            "at work, making an api explain itself.",
            "at work, somewhere between java and a deploy.",
        ]
    elif weekday and 18 <= hour < 23:
        options = [
            "bouldering.",
            "writing a song.",
            "contributing to open-source.",
        ]
    elif not weekday and 12 <= hour < 18:
        options = [
            "playing league of legends.",
            "bouldering and breaking more ribs.",
        ]
    elif hour >= 23 or hour < 1:
        options = [
            "watching mr. robot",
            "in a terminal, pretending to go to bed.",
            "making a small problem more interesting.",
        ]
    else:
        options = [
            "somewhere between a side project and a snack.",
        ]
    return options[(moment.weekday() * 24 + hour) % len(options)]

def weekend_countdown(moment: datetime) -> tuple[str, float]:
    if moment.weekday() in (5, 6):
        return "weekend now", 0.0
    days = (5 - moment.weekday()) % 7
    target = datetime.combine(moment.date() + timedelta(days=days), datetime.min.time(), tzinfo=BRT)
    hours = max(0, int(round((target - moment).total_seconds() / 3600)))
    return f"{hours}h until the weekend", float(hours)

def phase_text(solar: dict[str, float | str | bool], moon: dict[str, float | str | bool]) -> str:
    return str(solar["phase"])

def txt(text: str, x: float, y: float, size: float, fill: str, anchor: str = "start", tracking: float = 0, font: str = "mono", attrs: str = "") -> str:
    d, _ = text_path(text, x=x, y=y, font=font, size=size, anchor=anchor, tracking=tracking)
    return f'<path d="{d}" fill="{fill}" {attrs}/>'

def starfield(phase: str) -> str:
    rng = random.Random(508)
    if phase == "night":
        opacity = 0.86
    elif phase == "blue hour":
        opacity = 0.56
    elif phase in ("dawn", "dusk"):
        opacity = 0.20
    else:
        opacity = 0.035
    circles = []
    for index in range(28):
        x = rng.uniform(28, 812)
        y = rng.uniform(39, 139)
        r = rng.choice((0.55, 0.7, 0.85, 1.0))
        delay = -rng.uniform(0.0, 5.8)
        duration = rng.uniform(3.5, 6.4)
        circles.append(
            f'<circle class="star" cx="{n(x)}" cy="{n(y)}" r="{n(r)}" '
            f'style="animation-delay:{n(delay)}s;animation-duration:{n(duration)}s"/>'
        )
    return f'<g class="starfield" opacity="{n(opacity)}">{"".join(circles)}</g>'

def cloud_shapes(weather_factor: float) -> str:
    # the cloud silhouette is low-contrast
    clouds = [
        (74, 65, 1.05, 0.14, "cloud-a", -1.5),
        (330, 88, 0.82, 0.11, "cloud-b", -8.0),
        (596, 55, 0.72, 0.12, "cloud-c", -14.0),
    ]
    parts = []
    for x, y, scale, opacity, cls, delay in clouds:
        opacity *= weather_factor
        path = "M0 16 C0 10 7 8 13 8 C16 1 27 0 32 8 C39 6 48 9 48 16 Z"
        parts.append(
            f'<g class="cloud {cls}" style="animation-delay:{n(delay)}s;opacity:{n(opacity)}">'
            f'<g transform="translate({n(x)} {n(y)}) scale({n(scale)})">'
            f'<path d="{path}"/></g></g>'
        )
    return "".join(parts)

def moon_ring_ticks(cx: float, cy: float, hours_left: float) -> str:
    # a 96-tick ring that fills up as the weekend gets closer

    # empty at monday 00:00, one more tick per 1:25 H and full from
    # saturday 00:00 until it resets at monday 00:00
    tick_count = 96
    lit_count = int(round(clamp(1 - hours_left / 120, 0, 1) * tick_count))
    ticks = []
    for index in range(tick_count):
        angle = math.radians(-90 + index * 360 / tick_count)
        inner = 36.0
        outer = 41.0
        x1 = cx + math.cos(angle) * inner
        y1 = cy + math.sin(angle) * inner
        x2 = cx + math.cos(angle) * outer
        y2 = cy + math.sin(angle) * outer
        tick_class = "moon-tick moon-tick-lit" if index < lit_count else "moon-tick"
        ticks.append(
            f'<line class="{tick_class}" x1="{n(x1)}" y1="{n(y1)}" '
            f'x2="{n(x2)}" y2="{n(y2)}"/>'
        )
    return "".join(ticks)

def moon_shape(moon: dict[str, float | str | bool], phase: str) -> str:
    if not moon["visible"]:
        return ""
    cx = float(moon["x"])
    cy = float(moon["y"])
    radius = 28
    illumination = float(moon["illumination"])
    fraction = float(moon["fraction"])
    phase_is_waxing = 0 <= fraction < 0.5
    # cubic ellipse but preserves the left/right lit side for crescent and gibbous
    rx = radius * abs(1 - 2 * illumination)
    bulge_sign = 1 if (phase_is_waxing == (illumination < 0.5)) else -1
    control = rx * 1.333 * bulge_sign
    sweep = 1 if phase_is_waxing else 0
    lit_side_arc = f"A {n(radius)} {n(radius)} 0 0 {sweep}"
    terminator = (
        f"C {n(cx + control)} {n(cy + radius * 0.552)} "
        f"{n(cx + control)} {n(cy - radius * 0.552)} {n(cx)} {n(cy - radius)}"
    )
    moon_path = (
        f"M {n(cx)} {n(cy - radius)} {lit_side_arc} {n(cx)} {n(cy + radius)} "
        f"{terminator} Z"
    )
    opacity = 0.9 if phase in ("night", "blue hour") else 0.34
    return (
        f'<g class="moon" opacity="{n(opacity)}">'
        f'<circle cx="{n(cx)}" cy="{n(cy)}" r="{n(radius)}" fill="#0b1829" '
        f'stroke="#e9efd7" stroke-width="1.3" opacity=".9"/>'
        f'<path d="{moon_path}" fill="#edf1d6"/>'
        f'<circle cx="{n(cx - 8.8)}" cy="{n(cy - 8.9)}" r="3.1" fill="#a8b397" opacity=".17"/>'
        f'<circle cx="{n(cx + 10)}" cy="{n(cy + 7.7)}" r="2.4" fill="#a8b397" opacity=".13"/>'
        f'</g>'
    )

def sun_xy(solar: dict[str, float | str | bool]) -> tuple[float, float]:
    altitude = float(solar["altitude"])
    hour_angle = float(solar["hour_angle"])
    x = clamp(420 + hour_angle / 12 * 350, 48, 792)
    y = clamp(135 - clamp(altitude, -5, 90) * 0.84, 45, 154)
    return x, y

def weekend_ring(solar: dict[str, float | str | bool], moon: dict[str, float | str | bool],
                 phase: str, hours_left: float) -> str:
    # the ring circles the sun by day and the moon at night

    # when neither are in the sky (a moonless night) it keeps its own spot, so
    # every render has the ring
    sun_up = float(solar["altitude"]) > -5
    if phase in ("day", "golden hour") and sun_up:
        cx, cy = sun_xy(solar)
    elif moon["visible"]:
        cx, cy = float(moon["x"]), float(moon["y"])
    elif sun_up:
        cx, cy = sun_xy(solar)
    else:
        cx, cy = 744.0, 64.0
    return f'<g opacity=".9"><g class="moon-ring">{moon_ring_ticks(cx, cy, hours_left)}</g></g>'

def sun_shape(solar: dict[str, float | str | bool], phase: str) -> str:
    altitude = float(solar["altitude"])
    if altitude <= -5:
        return ""
    x, y = sun_xy(solar)
    opacity = clamp((altitude + 5) / 13, 0, 1)
    if phase == "day":
        opacity = 0.92
    return (
        f'<g class="sun" opacity="{n(opacity)}">'
        f'<circle cx="{n(x)}" cy="{n(y)}" r="56" fill="url(#sunGlow)"/>'
        f'<circle cx="{n(x)}" cy="{n(y)}" r="28" fill="#ffe39a"/>'
        f'<circle cx="{n(x - 6)}" cy="{n(y - 6)}" r="18.8" fill="#fff1bf" opacity=".75"/>'
        f'</g>'
    )

def skyline(phase: str) -> str:
    # cerrado, superquadras, torre de tv
    # torres com pratos de lámen
    if phase in ("day", "golden hour"):
        city = "#244851"
        ground = "#183631"
        distant = "#477064"
    elif phase in ("dawn", "dusk"):
        city = "#252d45"
        ground = "#17252d"
        distant = "#6a5b63"
    else:
        city = "#101d2b"
        ground = "#0c1c22"
        distant = "#263d4b"
    blocks = [
        (34, 184, 28, 20), (70, 176, 44, 28), (127, 188, 35, 16),
        (176, 179, 52, 25), (256, 187, 38, 17), (292, 174, 44, 30),
        (521, 184, 38, 20), (572, 176, 48, 28), (642, 186, 39, 18),
        (696, 178, 58, 26), (768, 186, 40, 18),
    ]
    building_paths = [
        f'<rect x="{x}" y="{y}" width="{w}" height="{204-y}" fill="{city}" opacity=".86"/>'
        for x, y, w, _ in blocks
    ]
    # lived-in
    if phase == "night":
        window_opacity = 0.94
    elif phase == "blue hour":
        window_opacity = 0.62
    elif phase in ("dawn", "dusk"):
        window_opacity = 0.28
    else:
        window_opacity = 0.08
    window_specs = (
        (79, 183, "", ""), (92, 193, "flicker-a", "-1.4s"),
        (194, 187, "", ""), (305, 181, "flicker-b", "-4.2s"),
        (587, 184, "", ""), (718, 187, "", ""),
    )
    windows = "".join(
        f'<rect class="city-window {cls}" x="{x}" y="{y}" width="2.1" height="1.7" '
        f'style="animation-delay:{delay}"/>'
        for x, y, cls, delay in window_specs
    )
    return (
        f'<g class="skyline">'
        f'<path d="M0 202 C78 197 122 201 186 199 C248 196 306 202 374 199 '
        f'C452 196 512 201 583 198 C655 195 730 200 840 197 L840 211 L0 211 Z" fill="{distant}" opacity=".54"/>'
        f'{"".join(building_paths)}<g class="city-windows" opacity="{n(window_opacity)}">{windows}</g>'
        # torre de tv
        f'<path d="M205 204 L211 119 L217 204 Z" fill="{city}"/>'
        f'<path d="M208 153 H214 M207 170 H215 M206 187 H216" stroke="{ground}" stroke-width="1.3" opacity=".85"/>'
        f'<rect x="200" y="145" width="22" height="5" rx="2" fill="{city}"/>'
        f'<path d="M211 145 V104" stroke="{city}" stroke-width="1.5"/>'
        f'<circle cx="211" cy="102" r="1.7" fill="{city}"/>'
        # as torres, plataforma pra alinhar, domo e pratinhos de lámen
        f'<rect x="399" y="138" width="14" height="66" fill="{city}"/>'
        f'<rect x="423" y="128" width="14" height="76" fill="{city}"/>'
        f'<rect x="366" y="198" width="128" height="6" fill="{city}"/>'
        f'<path d="M372 198 A21.5 21.5 0 0 1 415 198 Z" fill="{city}"/>'
        f'<path d="M438 175 H488 A25 25 0 0 1 438 175 Z" fill="{city}"/>'
        f'<path d="M0 204 H840 V211 H0 Z" fill="{ground}"/>'
        f'<path d="M0 203 C38 201 46 205 77 202 C112 200 130 205 158 202 C188 200 210 204 241 202 '
        f'C273 199 296 204 325 201 C355 199 376 204 408 201 C444 198 469 204 500 201 '
        f'C532 199 556 204 588 201 C620 199 652 204 684 201 C724 198 747 204 780 201 C804 199 823 202 840 201" '
        f'fill="none" stroke="{ground}" stroke-width="1.2" opacity=".9"/>'
        f'</g>'
    )

def build_svg(moment: datetime, weather: dict[str, str | float | int] | None) -> str:
    solar = solar_position(moment)
    moon = moon_position(moment)
    phase = phase_text(solar, moon)
    top, mid, low, horizon = PALETTES[phase]
    weekend_line, weekend_hours = weekend_countdown(moment)
    moon_pct = round(float(moon["illumination"]) * 100)
    if weather:
        temperature = f"{round(float(weather['temperature']))}°c"
        weather_label = str(weather["label"])
        code = int(weather["code"])
    else:
        temperature = ""
        weather_label = ""
        code = 0
    weather_factor = 1.35 if code >= 45 else (1.15 if code in (2, 3) else 0.95)
    time_text = moment.strftime("%H:%M")
    hud_text = f"brasília · {time_text} · {moon['name']} {moon_pct}%" + (f" · {temperature}" if temperature else "")
    sky_id = "skyGradient"
    body = (
        f'<rect x="0.5" y="0.5" width="839" height="279" rx="14" fill="var(--bg)" stroke="var(--border2)"/>'
        f'<rect x="1" y="1" width="838" height="209" rx="13" fill="url(#{sky_id})"/>'
        f'<g clip-path="url(#skyClip)">'
        f'<path d="M0 178 C130 167 230 182 344 174 C467 164 574 180 694 170 C749 166 799 171 840 168 L840 211 L0 211 Z" fill="{horizon}" opacity=".14"/>'
        f'{starfield(phase)}'
        f'{cloud_shapes(weather_factor)}'
        f'{sun_shape(solar, phase)}'
        f'{moon_shape(moon, phase)}'
        f'{weekend_ring(solar, moon, phase, weekend_hours)}'
        f'{skyline(phase)}'
        f'</g>'
        f'<rect x="1" y="210" width="838" height="69" fill="var(--bg)" opacity=".97"/>'
        f'<line x1="1" y1="210" x2="839" y2="210" stroke="var(--border2)"/>'
        f'<rect x="25" y="225" width="3" height="31" rx="1.5" fill="var(--accent)"/>'
        f'{txt("// brasília, right now", 42, 230, 10.2, "var(--accent)", tracking=0.45)}'
        f'{txt(hud_text, 42, 249, 11.6, "var(--bright)", tracking=0.1)}'
        f'{txt(f"jess is probably: {probably(moment)}", 42, 267, 9.9, "var(--text)", tracking=0.08)}'
        f'{txt(f"{phase} / utc-3", 813, 230, 9.1, "var(--dim)", anchor="end", tracking=0.24)}'
        f'{txt(weather_label, 813, 248, 9.1, "var(--text)", anchor="end", tracking=0.08) if weather_label else ""}'
        f'{txt(weekend_line, 813, 267, 9.1, "#9aa89f", anchor="end", tracking=0.08)}'
    )
    defs = (
        f'<linearGradient id="{sky_id}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="{top}"/><stop offset="58%" stop-color="{mid}"/>'
        f'<stop offset="100%" stop-color="{low}"/></linearGradient>'
        '<radialGradient id="sunGlow" cx="50%" cy="50%" r="50%">'
        '<stop offset="0%" stop-color="#ffe9ab" stop-opacity=".72"/>'
        '<stop offset="48%" stop-color="#ffd681" stop-opacity=".20"/>'
        '<stop offset="100%" stop-color="#ffd681" stop-opacity="0"/></radialGradient>'
        '<clipPath id="skyClip"><rect x="1" y="1" width="838" height="210" rx="13"/></clipPath>'
    )
    css = (
        css_vars()
        + '@keyframes twinkle{0%,100%{opacity:.28}50%{opacity:1}}'
        + '@keyframes cloud-a{0%{transform:translateX(-18px)}50%{transform:translateX(20px)}100%{transform:translateX(-18px)}}'
        + '@keyframes cloud-b{0%{transform:translateX(24px)}50%{transform:translateX(-26px)}100%{transform:translateX(24px)}}'
        + '@keyframes cloud-c{0%{transform:translateX(-30px)}50%{transform:translateX(10px)}100%{transform:translateX(-30px)}}'
        + '@keyframes sunPulse{0%,100%{transform:scale(1);transform-origin:center}50%{transform:scale(1.025);transform-origin:center}}'
        + '@keyframes ringTurn{to{transform:rotate(360deg);transform-origin:center}}'
        + '@keyframes windowFlicker{0%,100%{opacity:.62}43%{opacity:.82}49%{opacity:.38}56%{opacity:.72}}'
        + '.star{fill:#f4f0cf;animation:twinkle 4.8s ease-in-out infinite}'
        + '.cloud{fill:#fff7e7;transform-box:fill-box;transform-origin:center;will-change:transform}'
        + '.cloud-a{animation:cloud-a 27s ease-in-out infinite}.cloud-b{animation:cloud-b 34s ease-in-out infinite}.cloud-c{animation:cloud-c 39s ease-in-out infinite}'
        + '.sun{animation:sunPulse 8s ease-in-out infinite;transform-box:fill-box;transform-origin:center}'
        + '.moon-ring{animation:ringTurn 28s linear infinite;transform-box:fill-box;transform-origin:center}'
        + '.moon-tick{stroke:#71807a;stroke-width:1.9;stroke-linecap:round;opacity:.34}.moon-tick-lit{stroke:var(--accent-dim);opacity:.96}'
        + '.city-window{fill:#f1d08b;opacity:.68}.city-window.flicker-a{animation:windowFlicker 9s ease-in-out infinite}.city-window.flicker-b{animation:windowFlicker 13s ease-in-out infinite}'
        + '@media(prefers-reduced-motion:reduce){.star,.cloud,.sun,.moon-ring,.city-window{animation:none!important}}'
    )
    title = f"brasília, right now — {moment.strftime('%H:%M')}"
    desc = "an animated brasília, approximate moon phase, weather when available and a minimal silhouette for the city"
    return svg_doc(WIDTH, HEIGHT, body, css=css, defs=defs, title=title, desc=desc)

def main() -> None:
    parser = argparse.ArgumentParser(description="render the city svg")
    parser.add_argument("--at", help="ISO datetime; naïve values are brasília local time")
    parser.add_argument("--out", default="out/city.svg", help="output SVG path")
    parser.add_argument("--no-weather", action="store_true", help="skip the optional open-meteo request")
    args = parser.parse_args()
    moment = parse_moment(args.at)
    if args.no_weather:
        os.environ["CITY_NO_WEATHER"] = "1"
    weather = fetch_weather()
    svg = build_svg(moment, weather)
    write(args.out, svg)
    print(f"wrote {args.out} ({len(svg.encode('utf-8')) / 1024:.1f} KB) for {moment.isoformat()}")


if __name__ == "__main__":
    main()