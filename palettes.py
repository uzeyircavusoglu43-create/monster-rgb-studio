"""Curated 20-color Obsidian Studio palette, color utilities, and config persistence."""

from __future__ import annotations

import json
import math
import os
import re
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

# Exact 20 user-requested colors
PRESET_COLORS: List[Dict[str, str]] = [
    {"name": "Parlak Beyaz", "hex": "#FFFFFF"},
    {"name": "Kırık Beyaz", "hex": "#F2F2F2"},
    {"name": "Beyaz Duman", "hex": "#F5F5F5"},
    {"name": "Fildişi", "hex": "#FFFFF0"},
    {"name": "Gümüş", "hex": "#C0C0C0"},
    {"name": "Barut Grisi", "hex": "#708090"},
    {"name": "Koyu Barut Grisi", "hex": "#2F4F4F"},
    {"name": "Kraliyet Mavisi", "hex": "#4169E1"},
    {"name": "Gece Mavisi", "hex": "#191970"},
    {"name": "Lacivert", "hex": "#000080"},
    {"name": "Deniz Yeşili", "hex": "#2E8B57"},
    {"name": "Koyu Yeşil", "hex": "#008000"},
    {"name": "Olive", "hex": "#808000"},
    {"name": "Altın", "hex": "#FFD700"},
    {"name": "Ateş Turuncusu", "hex": "#FF5F00"},
    {"name": "Neon Kırmızı", "hex": "#FF1428"},
    {"name": "Kızıl", "hex": "#DC143C"},
    {"name": "Bordo", "hex": "#800000"},
    {"name": "Kozmik Magenta", "hex": "#B90A5F"},
    {"name": "Orkide Moru", "hex": "#DA70D6"},
]

BASE_EFFECT_STYLES: Tuple[str, ...] = (
    "static",
    "breathe",
    "dual",
    "supernova",
    "nebula",
    "rainbow",
)

VALID_MODES: Tuple[str, ...] = (
    "static",
    "breathe",
    "dual",
    "supernova",
    "nebula",
    "rainbow",
    "custom",
)

MAX_CUSTOM_EFFECT_COLORS = 10

SUPERNOVA_STOPS: List[str] = [
    "#FFFFFF",
    "#FFD700",
    "#FF5F00",
    "#FF1428",
    "#B90A5F",
    "#800000",
]

NEBULA_STOPS: List[str] = [
    "#191970",
    "#4169E1",
    "#DA70D6",
    "#B90A5F",
]

_HEX_RE = re.compile(r"^#?([0-9A-Fa-f]{6})$")


def normalize_hex(value: str) -> Optional[str]:
    """Normalize a 6-digit hex color string to '#RRGGBB' or return None if invalid."""
    if not isinstance(value, str):
        return None
    m = _HEX_RE.match(value.strip())
    if not m:
        return None
    return f"#{m.group(1).upper()}"


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    """Convert '#RRGGBB' (or 'RRGGBB') string to an (R, G, B) tuple."""
    norm = normalize_hex(hex_color)
    if norm is None:
        raise ValueError(f"Geçersiz HEX renk kodu: {hex_color!r}")
    return (int(norm[1:3], 16), int(norm[3:5], 16), int(norm[5:7], 16))


def rgb_to_hex(r: int, g: int, b: int) -> str:
    """Convert R, G, B integers (0..255) to '#RRGGBB'."""
    rc = max(0, min(255, int(round(r))))
    gc = max(0, min(255, int(round(g))))
    bc = max(0, min(255, int(round(b))))
    return f"#{rc:02X}{gc:02X}{bc:02X}"


def contrasting_text_color(color: str | Tuple[int, int, int]) -> str:
    """Return readable dark or light text hex color for a given background color."""
    if isinstance(color, str):
        r, g, b = hex_to_rgb(color)
    else:
        r, g, b = color
    luminance = 0.299 * r + 0.587 * g + 0.114 * b
    return "#0E1018" if luminance >= 145 else "#F4F6FB"


def interpolate_stops(stops: List[str], t: float) -> Tuple[int, int, int]:
    """Cyclically interpolate an RGB tuple across a list of hex color stops for t in [0, 1)."""
    if not stops:
        return (255, 255, 255)
    if len(stops) == 1:
        return hex_to_rgb(stops[0])

    n = len(stops)
    pos = (float(t) % 1.0) * n
    idx0 = int(pos) % n
    idx1 = (idx0 + 1) % n
    frac = pos - int(pos)

    r0, g0, b0 = hex_to_rgb(stops[idx0])
    r1, g1, b1 = hex_to_rgb(stops[idx1])
    return (
        max(0, min(255, round(r0 + (r1 - r0) * frac))),
        max(0, min(255, round(g0 + (g1 - g0) * frac))),
        max(0, min(255, round(b0 + (b1 - b0) * frac))),
    )


def sanitize_custom_colors(colors: Any) -> List[str]:
    """Return a clean list of 1..MAX_CUSTOM_EFFECT_COLORS normalized HEX colors."""
    cleaned: List[str] = []
    if isinstance(colors, list):
        for entry in colors:
            norm = normalize_hex(str(entry))
            if norm:
                cleaned.append(norm)
                if len(cleaned) >= MAX_CUSTOM_EFFECT_COLORS:
                    break
    return cleaned or ["#4169E1"]


def evaluate_custom_effect(
    base_style: str,
    colors: List[str],
    phase: float,
) -> Tuple[int, int, int]:
    """Compute the active RGB tuple for the 7th customizable effect mode."""
    clean = sanitize_custom_colors(colors)
    style = base_style if base_style in BASE_EFFECT_STYLES else "nebula"
    t_cycle = (float(phase) / (2.0 * math.pi)) % 1.0

    if style == "static":
        return hex_to_rgb(clean[0])

    if style == "breathe":
        n = len(clean)
        cycle_pos = (float(phase) / (2.0 * math.pi)) % n
        idx = int(cycle_pos) % n
        local_angle = (cycle_pos - int(cycle_pos)) * 2.0 * math.pi
        factor = 0.12 + 0.88 * (0.5 - 0.5 * math.cos(local_angle))
        r, g, b = hex_to_rgb(clean[idx])
        return (round(r * factor), round(g * factor), round(b * factor))

    if style == "dual":
        if len(clean) == 1:
            return hex_to_rgb(clean[0])
        if len(clean) == 2:
            r0, g0, b0 = hex_to_rgb(clean[0])
            r1, g1, b1 = hex_to_rgb(clean[1])
            t = 0.5 - 0.5 * math.cos(float(phase))
        else:
            n = len(clean)
            pos = t_cycle * n
            i0 = int(pos) % n
            i1 = (i0 + 1) % n
            r0, g0, b0 = hex_to_rgb(clean[i0])
            r1, g1, b1 = hex_to_rgb(clean[i1])
            t = 0.5 - 0.5 * math.cos((pos - int(pos)) * math.pi)
        return (
            max(0, min(255, round(r0 + (r1 - r0) * t))),
            max(0, min(255, round(g0 + (g1 - g0) * t))),
            max(0, min(255, round(b0 + (b1 - b0) * t))),
        )

    if style == "supernova":
        r, g, b = interpolate_stops(clean, t_cycle)
        flare = 0.72 + 0.28 * (0.5 + 0.5 * math.cos(float(phase) * 2.0))
        return (round(r * flare), round(g * flare), round(b * flare))

    if style == "nebula":
        r, g, b = interpolate_stops(clean, t_cycle)
        pulse = 0.45 + 0.55 * (0.5 - 0.5 * math.cos(float(phase) * 0.8))
        return (round(r * pulse), round(g * pulse), round(b * pulse))

    return interpolate_stops(clean, t_cycle)


def find_preset_name(
    hex_color: str, favorites: Optional[List[Dict[str, str]]] = None
) -> Optional[str]:
    """Return the Turkish display name matching a hex color, if any."""
    norm = normalize_hex(hex_color)
    if not norm:
        return None
    for item in PRESET_COLORS:
        if item["hex"].upper() == norm:
            return item["name"]
    if favorites:
        for fav in favorites:
            if normalize_hex(fav.get("hex", "")) == norm:
                return fav.get("name") or norm
    return None


class ConfigManager:
    """Load and save Monster RGB Kontrol preferences in UTF-8 JSON."""

    DEFAULTS: Dict[str, Any] = {
        "color": "#4169E1",
        "secondary_color": "#FFFFFF",
        "brightness": 100,
        "power": True,
        "mode": "static",
        "speed": 4,
        "favorites": [],
        "custom_effect_base": "nebula",
        "custom_effect_colors": ["#4169E1", "#DA70D6", "#FFFFFF"],
    }

    def __init__(self, config_path: Optional[str] = None) -> None:
        self.config_path = config_path or DEFAULT_CONFIG_PATH

    def load(self) -> Dict[str, Any]:
        """Load configuration from disk, validating all fields against safe defaults."""
        cfg = dict(self.DEFAULTS)
        cfg["favorites"] = []
        cfg["custom_effect_colors"] = list(self.DEFAULTS["custom_effect_colors"])

        if not os.path.isfile(self.config_path):
            return cfg

        try:
            with open(self.config_path, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
        except (OSError, ValueError, TypeError):
            return cfg

        if not isinstance(raw, dict):
            return cfg

        color = normalize_hex(raw.get("color", ""))
        if color:
            cfg["color"] = color

        sec_color = normalize_hex(raw.get("secondary_color", ""))
        if sec_color:
            cfg["secondary_color"] = sec_color

        try:
            brightness = int(raw.get("brightness", cfg["brightness"]))
            cfg["brightness"] = max(0, min(100, brightness))
        except (ValueError, TypeError):
            pass

        if isinstance(raw.get("power"), bool):
            cfg["power"] = raw["power"]

        mode = raw.get("mode")
        if mode in VALID_MODES:
            cfg["mode"] = mode

        try:
            speed = int(raw.get("speed", cfg["speed"]))
            cfg["speed"] = max(1, min(10, speed))
        except (ValueError, TypeError):
            pass

        raw_favs = raw.get("favorites")
        if isinstance(raw_favs, list):
            cleaned: List[Dict[str, str]] = []
            for entry in raw_favs:
                if not isinstance(entry, dict):
                    continue
                fhex = normalize_hex(entry.get("hex", ""))
                fname = str(entry.get("name", "")).strip()
                if fhex and fname:
                    cleaned.append({"name": fname[:32], "hex": fhex})
            cfg["favorites"] = cleaned

        cbase = raw.get("custom_effect_base")
        if cbase in BASE_EFFECT_STYLES:
            cfg["custom_effect_base"] = cbase

        if isinstance(raw.get("custom_effect_colors"), list):
            cfg["custom_effect_colors"] = sanitize_custom_colors(raw.get("custom_effect_colors"))

        return cfg

    def save(self, data: Dict[str, Any]) -> bool:
        """Persist configuration dictionary to JSON with UTF-8 encoding."""
        cbase = data.get("custom_effect_base")
        payload: Dict[str, Any] = {
            "color": normalize_hex(str(data.get("color", ""))) or self.DEFAULTS["color"],
            "secondary_color": normalize_hex(str(data.get("secondary_color", "")))
            or self.DEFAULTS["secondary_color"],
            "brightness": max(0, min(100, int(data.get("brightness", self.DEFAULTS["brightness"])))),
            "power": bool(data.get("power", self.DEFAULTS["power"])),
            "mode": data.get("mode") if data.get("mode") in VALID_MODES else self.DEFAULTS["mode"],
            "speed": max(1, min(10, int(data.get("speed", self.DEFAULTS["speed"])))),
            "favorites": [],
            "custom_effect_base": cbase if cbase in BASE_EFFECT_STYLES else self.DEFAULTS["custom_effect_base"],
            "custom_effect_colors": sanitize_custom_colors(
                data.get("custom_effect_colors", self.DEFAULTS["custom_effect_colors"])
            ),
        }

        for entry in data.get("favorites", []):
            if not isinstance(entry, dict):
                continue
            fhex = normalize_hex(str(entry.get("hex", "")))
            fname = str(entry.get("name", "")).strip()
            if fhex and fname:
                payload["favorites"].append({"name": fname[:32], "hex": fhex})

        parent = os.path.dirname(os.path.abspath(self.config_path))
        try:
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(self.config_path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=2)
            return True
        except OSError:
            return False
