"""
Daily True Citrapaksha Transit Chart Generator & Discord Webhook Poster
Server: midnight astro club (#daily-transits)
Palette: Dark Academia Burgundy-Obsidian & Antique Gold
"""

from __future__ import annotations

import datetime as dt
import io
import json
import math
import os
import random
import sys
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageDraw, ImageFont
from skyfield import almanac, eclipselib
from skyfield.api import Loader, Star, wgs84

# ---------------------------------------------------------------------------
# Constants & Jyotish Lookup Tables
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"
OUT_PNG = BASE_DIR / "latest_transit.png"

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
# Default reference location: Ahmedabad, Gujarat (for sunrise/reference display)
DEFAULT_LAT = 23.0225
DEFAULT_LON = 72.5714

RASIS = [
    "Aries", "Taurus", "Gemini", "Cancer",
    "Leo", "Virgo", "Libra", "Scorpio",
    "Sagittarius", "Capricorn", "Aquarius", "Pisces",
]

RASI_SHORT = [
    "Ar", "Ta", "Ge", "Cn", "Le", "Vi",
    "Li", "Sc", "Sg", "Cp", "Aq", "Pi",
]

NAKSHATRAS = [
    ("Ashwini", "Ketu"), ("Bharani", "Venus"), ("Krittika", "Sun"),
    ("Rohini", "Moon"), ("Mrigashira", "Mars"), ("Ardra", "Rahu"),
    ("Punarvasu", "Jupiter"), ("Pushya", "Saturn"), ("Ashlesha", "Mercury"),
    ("Magha", "Ketu"), ("Purva Phalguni", "Venus"), ("Uttara Phalguni", "Sun"),
    ("Hasta", "Moon"), ("Chitra", "Mars"), ("Swati", "Rahu"),
    ("Vishakha", "Jupiter"), ("Anuradha", "Saturn"), ("Jyeshtha", "Mercury"),
    ("Mula", "Ketu"), ("Purva Ashadha", "Venus"), ("Uttara Ashadha", "Sun"),
    ("Shravana", "Moon"), ("Dhanishta", "Mars"), ("Shatabhisha", "Rahu"),
    ("Purva Bhadrapada", "Jupiter"), ("Uttara Bhadrapada", "Saturn"), ("Revati", "Mercury"),
]

TITHIS = [
    "Pratipada", "Dwitiya", "Tritiya", "Chaturthi", "Panchami",
    "Shashthi", "Saptami", "Ashtami", "Navami", "Dashami",
    "Ekadashi", "Dwadashi", "Trayodashi", "Chaturdashi", "Purnima",
    "Pratipada", "Dwitiya", "Tritiya", "Chaturthi", "Panchami",
    "Shashthi", "Saptami", "Ashtami", "Navami", "Dashami",
    "Ekadashi", "Dwadashi", "Trayodashi", "Chaturdashi", "Amavasya",
]

YOGAS = [
    "Vishkambha", "Priti", "Ayushman", "Saubhagya", "Shobhana",
    "Atiganda", "Sukarma", "Dhriti", "Shula", "Ganda",
    "Vriddhi", "Dhruva", "Vyaghata", "Harshana", "Vajra",
    "Siddhi", "Vyatipata", "Variyan", "Parigha", "Shiva",
    "Siddha", "Sadhya", "Shubha", "Shukla", "Brahma",
    "Indra", "Vaidhriti",
]

MOVABLE_KARANAS = [
    "Bava", "Balava", "Kaulava", "Taitila", "Gara", "Vanija", "Vishti (Bhadra)",
]

VARAS = [
    "Somavara (Mon)", "Mangalavara (Tue)", "Budhavara (Wed)",
    "Guruvara (Thu)", "Shukravara (Fri)", "Shanivara (Sat)", "Ravivara (Sun)",
]

GRAHAS = [
    ("Sun", "Su", "sun"),
    ("Moon", "Mo", "moon"),
    ("Mars", "Ma", "mars"),
    ("Mercury", "Me", "mercury"),
    ("Jupiter", "Ju", "jupiter barycenter"),
    ("Venus", "Ve", "venus"),
    ("Saturn", "Sa", "saturn barycenter"),
]

# Dark Academia Burgundy-Obsidian & Antique Gold Palette
BG_DARK = (16, 6, 8, 255)
PANEL_BG = (24, 9, 13, 255)
CHART_BG = (20, 7, 11, 255)
GOLD = (205, 166, 104, 255)
GOLD_BRIGHT = (238, 206, 146, 255)
GOLD_DIM = (122, 86, 48, 255)
IVORY = (242, 228, 200, 255)
MUTED = (176, 148, 122, 255)
RETRO = (224, 108, 108, 255)
ACCENT_RED = (108, 26, 34, 255)


# ---------------------------------------------------------------------------
# Ephemeris & Panchanga Computation (True Citrapaksha)
# ---------------------------------------------------------------------------

def norm360(x: float) -> float:
    return x % 360.0


def fmt_dms(deg_in_sign: float) -> str:
    d = int(deg_in_sign)
    m = int((deg_in_sign - d) * 60)
    return f"{d:02d}°{m:02d}'"


def nakshatra_info(sid_lon: float) -> tuple[str, int, str]:
    span = 360.0 / 27.0
    idx = int(norm360(sid_lon) / span)
    pada = int((norm360(sid_lon) - idx * span) / (span / 4.0)) + 1
    name, lord = NAKSHATRAS[idx]
    return name, pada, lord


def citra_ayanamsa(earth: Any, t: Any) -> float:
    """True Citrapaksha: Spica at 180 deg, same star position as the tantricastro.com calculators."""
    spica = Star(ra_hours=13.419883194, dec_degrees=-11.161319)
    return norm360(earth.at(t).observe(spica).ecliptic_latlon(epoch=t)[1].degrees - 180.0)


def mean_rahu_tropical(jd_ut: float) -> float:
    """Mean Lunar Ascending Node (Rahu) tropical longitude in degrees (Meeus)."""
    T = (jd_ut - 2451545.0) / 36525.0
    omega = (
        125.0445479
        - 1934.1362891 * T
        + 0.0020754 * T * T
        + (T ** 3) / 467441.0
        - (T ** 4) / 60616000.0
    )
    return norm360(omega)


def compute_transits(now_utc: dt.datetime) -> dict[str, Any]:
    loader = Loader(str(BASE_DIR))
    eph = loader("de421.bsp")
    ts = loader.timescale()
    earth = eph["earth"]

    t0 = ts.utc(now_utc.year, now_utc.month, now_utc.day, now_utc.hour, now_utc.minute, now_utc.second)
    dt_step = now_utc + dt.timedelta(hours=1)
    t1 = ts.utc(dt_step.year, dt_step.month, dt_step.day, dt_step.hour, dt_step.minute, dt_step.second)

    jd_ut = t0.ut1
    ayanamsa = citra_ayanamsa(earth, t0)

    planets: list[dict[str, Any]] = []
    sun_lon = 0.0
    moon_lon = 0.0

    for name, code, body_key in GRAHAS:
        body = eph[body_key]
        _, lon0, _ = (body - earth).at(t0).ecliptic_latlon(epoch=t0)
        _, lon1, _ = (body - earth).at(t1).ecliptic_latlon(epoch=t1)
        trop0 = norm360(lon0.degrees)
        trop1 = norm360(lon1.degrees)
        delta = (trop1 - trop0 + 540.0) % 360.0 - 180.0
        retro = (delta < 0) and (name not in ("Sun", "Moon"))

        lon = norm360(trop0 - ayanamsa)
        rasi_idx = int(lon // 30)
        deg_in_rasi = lon % 30.0
        nak_name, pada, nak_lord = nakshatra_info(lon)
        if name == "Sun":
            sun_lon = lon
        if name == "Moon":
            moon_lon = lon
        planets.append({
            "name": name,
            "code": code,
            "lon": lon,
            "rasi_idx": rasi_idx,
            "rasi_num": rasi_idx + 1,
            "rasi": RASIS[rasi_idx],
            "rasi_short": RASI_SHORT[rasi_idx],
            "deg_in_rasi": deg_in_rasi,
            "dms": fmt_dms(deg_in_rasi),
            "nakshatra": nak_name,
            "pada": pada,
            "nak_lord": nak_lord,
            "retro": retro,
            "is_node": False,
        })

    # Mean Rahu & Ketu (sidereal)
    rahu_lon = norm360(mean_rahu_tropical(jd_ut) - ayanamsa)
    r_rasi = int(rahu_lon // 30)
    r_nak, r_pada, r_lord = nakshatra_info(rahu_lon)
    planets.append({
        "name": "Rahu",
        "code": "Ra",
        "lon": rahu_lon,
        "rasi_idx": r_rasi,
        "rasi_num": r_rasi + 1,
        "rasi": RASIS[r_rasi],
        "rasi_short": RASI_SHORT[r_rasi],
        "deg_in_rasi": rahu_lon % 30.0,
        "dms": fmt_dms(rahu_lon % 30.0),
        "nakshatra": r_nak,
        "pada": r_pada,
        "nak_lord": r_lord,
        "retro": False,
        "is_node": True,
    })

    ketu_lon = norm360(rahu_lon + 180.0)
    k_rasi = int(ketu_lon // 30)
    k_nak, k_pada, k_lord = nakshatra_info(ketu_lon)
    planets.append({
        "name": "Ketu",
        "code": "Ke",
        "lon": ketu_lon,
        "rasi_idx": k_rasi,
        "rasi_num": k_rasi + 1,
        "rasi": RASIS[k_rasi],
        "rasi_short": RASI_SHORT[k_rasi],
        "deg_in_rasi": ketu_lon % 30.0,
        "dms": fmt_dms(ketu_lon % 30.0),
        "nakshatra": k_nak,
        "pada": k_pada,
        "nak_lord": k_lord,
        "retro": False,
        "is_node": True,
    })

    # Panchanga calculations
    diff = norm360(moon_lon - sun_lon)
    tithi_idx = int(diff // 12.0)  # 0..29
    paksha = "Shukla" if tithi_idx < 15 else "Krishna"
    tithi_name = TITHIS[tithi_idx]
    tithi_num = (tithi_idx % 15) + 1

    yoga_idx = int(norm360(sun_lon + moon_lon) // (360.0 / 27.0))
    yoga_name = YOGAS[yoga_idx]

    # Karana (6 degrees each, 60 half-tithis)
    half_tithi = int(diff // 6.0)
    if half_tithi == 0:
        karana_name = "Kimstughna"
    elif half_tithi == 57:
        karana_name = "Shakuni"
    elif half_tithi == 58:
        karana_name = "Chatushpada"
    elif half_tithi == 59:
        karana_name = "Naga"
    else:
        karana_name = MOVABLE_KARANAS[(half_tithi - 1) % 7]

    now_ist = now_utc.astimezone(IST)
    vara_name = VARAS[now_ist.weekday()]
    moon_p = planets[1]

    return {
        "now_ist": now_ist,
        "ayanamsa": ayanamsa,
        "panchanga": {
            "vara": vara_name,
            "paksha": paksha,
            "tithi": tithi_name,
            "tithi_num": tithi_num,
            "nakshatra": moon_p["nakshatra"],
            "pada": moon_p["pada"],
            "nak_lord": moon_p["nak_lord"],
            "moon_rasi": moon_p["rasi"],
            "yoga": yoga_name,
            "karana": karana_name,
        },
        "planets": planets,
    }


# ---------------------------------------------------------------------------
# Sky alerts for the next 24 hours
# ---------------------------------------------------------------------------

def sky_alerts(now_utc: dt.datetime) -> list[str]:
    """Sign changes, stations, full and new moon, eclipses, and Ekadashi at sunrise in Ahmedabad."""
    loader = Loader(str(BASE_DIR))
    eph, ts, step = loader("de421.bsp"), loader.timescale(), 10
    earth, start = eph["earth"], now_utc.replace(second=0, microsecond=0)
    t = ts.utc(start.year, start.month, start.day, start.hour, range(start.minute, start.minute + 1441, step))
    ayan = citra_ayanamsa(earth, t)
    vec = {name: (eph[key] - earth).at(t) for name, _, key in GRAHAS}
    trop = {name: v.ecliptic_latlon(epoch=t)[1].degrees for name, v in vec.items()}
    lon = {name: (x - ayan) % 360 for name, x in trop.items()}
    lon["Rahu"] = (mean_rahu_tropical(t.ut1) - ayan) % 360
    lon["Ketu"] = (lon["Rahu"] + 180) % 360

    def at(i: int) -> str:
        w = (start + dt.timedelta(minutes=step * int(i))).astimezone(IST)
        return f"{w:%a} {w:%I:%M %p} IST".replace(" 0", " ")

    out = []
    for name, x in lon.items():
        sign = (x // 30).astype(int)
        for i in (sign[1:] != sign[:-1]).nonzero()[0]:
            if name != "Moon":
                out.append(f"**{name}** enters **{RASIS[sign[i + 1]]}**, around {at(i)}")
        if name not in ("Sun", "Moon", "Rahu", "Ketu"):
            back = ((trop[name][1:] - trop[name][:-1] + 540) % 360 - 180) < 0
            for i in (back[1:] != back[:-1]).nonzero()[0]:
                out.append(f"**{name}** turns **{'retrograde' if back[i + 1] else 'direct'}** in {RASIS[sign[i]]}")

    diff = (lon["Moon"] - lon["Sun"]) % 360
    for i in ((diff[1:] >= 180) & (diff[:-1] < 180)).nonzero()[0]:
        out.append(f"**Purnima** is exact around {at(i)}")
    for i in (diff[1:] < diff[:-1] - 180).nonzero()[0]:
        out.append(f"**Amavasya** is exact around {at(i)}")

    for when, kind in zip(*eclipselib.lunar_eclipses(t[0], t[-1], eph)[:2]):
        if kind:  # 0 is penumbral, which nobody notices
            w = when.utc_datetime().astimezone(IST)
            out.append(f"**{eclipselib.LUNAR_ECLIPSES[kind]} lunar eclipse**, deepest around {w:%a %I:%M %p} IST")
    # solar: how close the axis of the Moon's shadow passes to the centre of the Earth, in Earth radii
    sun, moon = vec["Sun"].position.km, vec["Moon"].position.km
    axis = (moon - sun) / ((moon - sun) ** 2).sum(axis=0) ** 0.5
    miss = ((moon - (moon * axis).sum(axis=0) * axis) ** 2).sum(axis=0) ** 0.5 / 6371
    miss[(moon * sun).sum(axis=0) < 0] = 99  # near full moon the axis points away
    i = int(miss.argmin())
    if miss[i] < 1.5 and 0 < i < len(miss) - 1:
        out.append(f"**{'solar eclipse' if miss[i] < 1 else 'partial solar eclipse'}**, deepest around {at(i)}, seen only from part of the world")

    day = start.astimezone(IST).replace(hour=0, minute=0)
    rises, _ = almanac.find_discrete(ts.from_datetime(day), ts.from_datetime(day + dt.timedelta(days=1)),
                                     almanac.sunrise_sunset(eph, wgs84.latlon(DEFAULT_LAT, DEFAULT_LON)))
    tithi = int(norm360(sum(s * (eph[k] - earth).at(rises[0]).ecliptic_latlon(epoch=rises[0])[1].degrees
                            for s, k in ((1, "moon"), (-1, "sun")))) // 12)
    if tithi in (10, 25):  # ponytail: misses an Ekadashi that touches no sunrise; almanacs settle those by sect
        out.append(f"**{'Shukla' if tithi == 10 else 'Krishna'} Ekadashi** today, by the tithi at sunrise in Ahmedabad")
    return out

# ---------------------------------------------------------------------------
# Font Loading Helper
# ---------------------------------------------------------------------------

def load_font(size: int, bold: bool = False, serif: bool = False) -> ImageFont.FreeTypeFont:
    candidates: list[str] = []
    if serif:
        candidates += [
            r"C:\Windows\Fonts\georgia.ttf" if not bold else r"C:\Windows\Fonts\georgiab.ttf",
            r"C:\Windows\Fonts\times.ttf" if not bold else r"C:\Windows\Fonts\timesbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
        ]
    candidates += [
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\calibrib.ttf" if bold else r"C:\Windows\Fonts\calibri.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


# ---------------------------------------------------------------------------
# Render North Indian Diamond Transit Chart + Graha Table
# ---------------------------------------------------------------------------

def render_transit_png(data: dict[str, Any]) -> bytes:
    W, H = 1400, 820
    img = Image.new("RGBA", (W, H), BG_DARK)

    # Subtle burgundy-gold radial background glow + fine star dust
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for r in range(520, 40, -16):
        a = int(18 * (1 - r / 520) ** 2.0)
        gd.ellipse((350 - r, 410 - r, 350 + r, 410 + r), fill=(98, 22, 32, a))
    for r in range(380, 40, -20):
        a = int(10 * (1 - r / 380) ** 2.2)
        gd.ellipse((1160 - r, 140 - r, 1160 + r, 140 + r), fill=(160, 115, 55, a))
    img = Image.alpha_composite(img, glow)

    rng = random.Random(int(data["now_ist"].strftime("%Y%m%d")))
    d = ImageDraw.Draw(img)
    for _ in range(95):
        x = rng.randint(12, W - 12)
        y = rng.randint(12, H - 12)
        r = rng.choice([1, 1, 1, 2])
        a = rng.randint(45, 130)
        d.ellipse((x - r, y - r, x + r, y + r), fill=(238, 210, 160, a))

    # Outer ornate double frame
    d.rectangle((18, 18, W - 18, H - 18), outline=GOLD_DIM, width=2)
    d.rectangle((26, 26, W - 26, H - 26), outline=GOLD, width=2)

    # Fonts
    f_title = load_font(34, bold=True, serif=True)
    f_sub = load_font(18, bold=False, serif=False)
    f_sec = load_font(17, bold=True, serif=True)
    f_house_num = load_font(18, bold=True, serif=True)
    f_graha = load_font(20, bold=True, serif=False)
    f_tbl_hdr = load_font(15, bold=True, serif=False)
    f_tbl = load_font(18, bold=False, serif=False)
    f_tbl_b = load_font(18, bold=True, serif=False)
    f_small = load_font(14, bold=False, serif=False)

    # Header bar
    now_ist = data["now_ist"]
    panch = data["panchanga"]
    d.text((54, 44), "MIDNIGHT ASTRO CLUB  |  DAILY TRANSITS", font=f_title, fill=GOLD_BRIGHT)
    date_str = now_ist.strftime("%A, %d %B %Y  •  %I:%M %p IST")
    meta_str = f"{date_str}   •   True Citrapaksha ({data['ayanamsa']:.2f}°)   •   Gochara (Aries = H1)"
    d.text((56, 88), meta_str, font=f_sub, fill=MUTED)
    d.line((54, 122, W - 54, 122), fill=GOLD_DIM, width=2)

    # Left: North Indian Diamond Kundali
    c_size = 576
    x0, y0 = 56, 152
    x1, y1 = x0 + c_size, y0 + c_size
    cx, cy = x0 + c_size // 2, y0 + c_size // 2

    # Chart surface + double antique gold border
    d.rectangle((x0 - 8, y0 - 8, x1 + 8, y1 + 8), outline=GOLD_DIM, width=2)
    d.rectangle((x0, y0, x1, y1), fill=CHART_BG, outline=GOLD, width=3)

    # Diagonals (TL-BR, TR-BL) & inner diamond (T-R-B-L)
    d.line((x0, y0, x1, y1), fill=GOLD, width=2)
    d.line((x1, y0, x0, y1), fill=GOLD, width=2)
    d.polygon([(cx, y0), (x1, cy), (cx, y1), (x0, cy)], outline=GOLD_BRIGHT, width=3)

    # Subtle corner ornaments
    for px, py in [(x0, y0), (x1, y0), (x0, y1), (x1, y1), (cx, y0), (cx, y1), (x0, cy), (x1, cy)]:
        d.ellipse((px - 4, py - 4, px + 4, py + 4), fill=GOLD_BRIGHT)

    # Group planets by Rasi (House 1 = Aries, fixed Gochara)
    by_house: dict[int, list[str]] = {i: [] for i in range(1, 13)}
    for p in data["planets"]:
        label = p["code"]
        if p["retro"]:
            label += "*"
        elif p["is_node"]:
            label += "°"
        by_house[p["rasi_num"]].append(label)

    # Rasi number anchor coordinates (inside each house near its inner apex)
    num_pos = {
        1: (cx, y0 + c_size * 0.41),
        2: (x0 + c_size * 0.25, y0 + c_size * 0.20),
        3: (x0 + c_size * 0.19, y0 + c_size * 0.25),
        4: (x0 + c_size * 0.41, cy),
        5: (x0 + c_size * 0.19, y0 + c_size * 0.75),
        6: (x0 + c_size * 0.25, y0 + c_size * 0.80),
        7: (cx, y0 + c_size * 0.59),
        8: (x0 + c_size * 0.75, y0 + c_size * 0.80),
        9: (x0 + c_size * 0.81, y0 + c_size * 0.75),
        10: (x0 + c_size * 0.59, cy),
        11: (x0 + c_size * 0.81, y0 + c_size * 0.25),
        12: (x0 + c_size * 0.75, y0 + c_size * 0.20),
    }

    # Planet text centers per house
    body_pos = {
        1: (cx, y0 + c_size * 0.23),
        2: (x0 + c_size * 0.25, y0 + c_size * 0.09),
        3: (x0 + c_size * 0.09, y0 + c_size * 0.25),
        4: (x0 + c_size * 0.23, cy),
        5: (x0 + c_size * 0.09, y0 + c_size * 0.75),
        6: (x0 + c_size * 0.25, y0 + c_size * 0.91),
        7: (cx, y0 + c_size * 0.77),
        8: (x0 + c_size * 0.75, y0 + c_size * 0.91),
        9: (x0 + c_size * 0.91, y0 + c_size * 0.75),
        10: (x0 + c_size * 0.77, cy),
        11: (x0 + c_size * 0.91, y0 + c_size * 0.25),
        12: (x0 + c_size * 0.75, y0 + c_size * 0.09),
    }

    for h_num in range(1, 13):
        nx, ny = num_pos[h_num]
        d.text((nx, ny), str(h_num), font=f_house_num, fill=GOLD_DIM, anchor="mm")

        plist = by_house[h_num]
        if plist:
            bx, by = body_pos[h_num]
            # Wrap neatly in rows of 2 if crowded
            if len(plist) <= 2:
                txt = "  ".join(plist)
                d.text((bx, by), txt, font=f_graha, fill=IVORY, anchor="mm")
            else:
                lines = [" ".join(plist[i:i + 2]) for i in range(0, len(plist), 2)]
                line_h = 24
                start_y = by - (len(lines) - 1) * line_h / 2
                for idx, ln in enumerate(lines):
                    d.text((bx, start_y + idx * line_h), ln, font=f_graha, fill=IVORY, anchor="mm")

    # Legend beneath chart
    d.text(
        (x0, y1 + 22),
        "* Retrograde   •   ° Lunar Node (Mean)   •   North Indian Kundali (Fixed Mesha = 1)",
        font=f_small,
        fill=MUTED,
    )

    # Right Side: Panchanga Card + Graha Position Table
    rx0, rx1 = 682, W - 54
    d.rectangle((rx0, 152, rx1, 326), fill=PANEL_BG, outline=GOLD_DIM, width=2)
    d.rectangle((rx0, 152, rx1, 188), fill=ACCENT_RED)
    d.text((rx0 + 18, 170), "DAILY PANCHANGA", font=f_sec, fill=GOLD_BRIGHT, anchor="lm")

    p_rows = [
        ("Tithi", f"{panch['paksha']} {panch['tithi']} ({panch['tithi_num']})"),
        ("Vara", panch["vara"]),
        ("Moon Nakshatra", f"{panch['nakshatra']} · Pada {panch['pada']} ({panch['nak_lord']})"),
        ("Moon Sign", panch["moon_rasi"]),
        ("Yoga  /  Karana", f"{panch['yoga']}  /  {panch['karana']}"),
    ]
    py = 205
    for label, val in p_rows:
        d.text((rx0 + 18, py), label, font=f_tbl_hdr, fill=GOLD)
        d.text((rx0 + 190, py - 2), val, font=f_tbl_b, fill=IVORY)
        py += 23

    # Graha table
    ty0 = 344
    ty1 = 736
    d.rectangle((rx0, ty0, rx1, ty1), fill=PANEL_BG, outline=GOLD_DIM, width=2)
    d.rectangle((rx0, ty0, rx1, ty0 + 36), fill=ACCENT_RED)
    d.text((rx0 + 18, ty0 + 18), "GRAHA", font=f_tbl_hdr, fill=GOLD_BRIGHT, anchor="lm")
    d.text((rx0 + 165, ty0 + 18), "SIGN & DEG", font=f_tbl_hdr, fill=GOLD_BRIGHT, anchor="lm")
    d.text((rx0 + 365, ty0 + 18), "NAKSHATRA (PADA)", font=f_tbl_hdr, fill=GOLD_BRIGHT, anchor="lm")
    d.text((rx0 + 585, ty0 + 18), "LORD", font=f_tbl_hdr, fill=GOLD_BRIGHT, anchor="lm")

    row_y = ty0 + 58
    for i, p in enumerate(data["planets"]):
        if i % 2 == 1:
            d.rectangle((rx0 + 2, row_y - 17, rx1 - 2, row_y + 18), fill=(32, 12, 17, 255))
        g_label = p["name"]
        g_color = IVORY
        if p["retro"]:
            g_label += " (R)"
            g_color = RETRO
        d.text((rx0 + 18, row_y), g_label, font=f_tbl_b, fill=g_color, anchor="lm")
        d.text((rx0 + 165, row_y), f"{p['rasi']} {p['dms']}", font=f_tbl, fill=IVORY, anchor="lm")
        d.text((rx0 + 365, row_y), f"{p['nakshatra']} (P{p['pada']})", font=f_tbl, fill=IVORY, anchor="lm")
        d.text((rx0 + 585, row_y), p["nak_lord"], font=f_tbl, fill=MUTED, anchor="lm")
        row_y += 37

    # Footer watermark
    d.text(
        (rx1, H - 38),
        "generated via NASA JPL DE421 (True Citrapaksha)  •  midnight astro club",
        font=f_small,
        fill=GOLD_DIM,
        anchor="rm",
    )

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Discord Webhook Sender
# ---------------------------------------------------------------------------

def load_webhook_url() -> str | None:
    url = os.environ.get("DISCORD_TRANSIT_WEBHOOK", "").strip()
    if url:
        return url
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line.startswith("DISCORD_TRANSIT_WEBHOOK="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def post_to_discord(webhook_url: str, data: dict[str, Any], png_bytes: bytes) -> None:
    now_ist = data["now_ist"]
    panch = data["panchanga"]

    lines = [
        f"✦ **DAILY TRANSITS | {now_ist.strftime('%a, %d %b %Y')}**",
        f"**Tithi:** {panch['paksha']} {panch['tithi']} ({panch['tithi_num']}) · **Vara:** {panch['vara']}",
        f"**Moon:** {panch['moon_rasi']} · **Nakshatra:** {panch['nakshatra']} (P{panch['pada']}, {panch['nak_lord']})",
        f"**Yoga:** {panch['yoga']} · **Karana:** {panch['karana']}",
        "",
        "```text",
    ]
    for p in data["planets"]:
        rflag = " (R)" if p["retro"] else ""
        lines.append(
            f"{p['code']}  {p['rasi_short']} {p['dms']} | {p['nakshatra']} P{p['pada']}{rflag}"
        )
    lines.append("```")

    if data.get("alerts"):
        lines += ["**SKY ALERTS, NEXT 24 HOURS**", *(f"\u2726 {a}" for a in data["alerts"])]
    lines.append("<@&1587371294197022821>")  # Daily Transits Ping role
    payload = {
        "username": "midnight transits",
        "content": "\n".join(lines),
        "allowed_mentions": {"roles": ["1587371294197022821"]},
    }

    resp = requests.post(
        webhook_url,
        data={"payload_json": json.dumps(payload)},
        files={"file": ("daily_transit.png", png_bytes, "image/png")},
        timeout=30,
    )
    if resp.status_code >= 300:
        raise RuntimeError(f"Discord webhook failed: {resp.status_code} {resp.text}")


def main() -> int:
    render_only = "--render-only" in sys.argv
    now_utc = dt.datetime.now(dt.timezone.utc)
    data = compute_transits(now_utc)
    try:
        data["alerts"] = sky_alerts(now_utc)
    except Exception as e:  # the daily post matters more than the extras
        print(f"ALERTS FAILED: {e}", file=sys.stderr)
    print("ALERTS:", data.get("alerts"))
    png_bytes = render_transit_png(data)

    BASE_DIR.mkdir(parents=True, exist_ok=True)
    OUT_PNG.write_bytes(png_bytes)
    print(f"RENDERED: {OUT_PNG} ({len(png_bytes)} bytes)")

    if render_only:
        return 0

    webhook_url = load_webhook_url()
    if not webhook_url:
        print("ERROR: DISCORD_TRANSIT_WEBHOOK not set in env or .env", file=sys.stderr)
        return 1

    post_to_discord(webhook_url, data, png_bytes)
    print("POSTED TO DISCORD OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
