"""RGB Studio — Obsidian Studio UI for Clevo DCHU RGB keyboards."""

from __future__ import annotations

import argparse
import colorsys
import ctypes
import math
import os
import sys
import tkinter as tk
from tkinter import colorchooser, ttk
from typing import Any, Callable, Dict, List, Optional, Tuple

from hardware import ClevoRGBController, detect_system_model
from palettes import (
    BASE_EFFECT_STYLES,
    MAX_CUSTOM_EFFECT_COLORS,
    NEBULA_STOPS,
    PRESET_COLORS,
    SUPERNOVA_STOPS,
    VALID_MODES,
    ConfigManager,
    contrasting_text_color,
    evaluate_custom_effect,
    find_preset_name,
    hex_to_rgb,
    interpolate_stops,
    normalize_hex,
    rgb_to_hex,
    sanitize_custom_colors,
)
from tray import SingleInstanceGuard, SystemTrayIcon, ensure_app_icon, notify_existing_instance

# Obsidian Studio Palette
BG_APP = "#08090E"
BG_PANEL = "#11131D"
BG_SURFACE = "#181B29"
BG_HOVER = "#22273A"
BG_INPUT = "#0C0E16"
BORDER_HAIRLINE = "#1E2336"
BORDER_STRONG = "#2D344F"
TEXT_PRIMARY = "#F4F6FB"
TEXT_MUTED = "#8B94AD"
TEXT_DIM = "#5C647C"
FALLBACK_ACCENT = "#8A2BE2"
STATUS_OK = "#10B981"
STATUS_WARN = "#F59E0B"
STATUS_ERR = "#EF4444"

FONT_FAMILY = "Segoe UI"
ANIM_INTERVAL_MS = 65  # ~15 Hz smooth updates without flooding EC

MODE_INFO: List[Tuple[str, str, str, List[str]]] = [
    (
        "static",
        "Sabit Renk",
        "Tek renkte sabit parlama",
        ["#4169E1"],
    ),
    (
        "breathe",
        "Nefes Alma",
        "Yumuşak yanıp sönme ritmi",
        ["#101836", "#4169E1", "#101836"],
    ),
    (
        "dual",
        "İki Renk Geçişi",
        "1. ve 2. renk arası geçiş",
        ["#4169E1", "#FFFFFF"],
    ),
    (
        "supernova",
        "Süpernova",
        "Beyazdan kozmik mora patlama",
        ["#FFFFFF", "#FFD700", "#FF5F00", "#FF1428", "#B90A5F", "#800000"],
    ),
    (
        "nebula",
        "Nebula Nabzı",
        "Mavi ve orkide moru aurası",
        ["#191970", "#4169E1", "#DA70D6", "#B90A5F"],
    ),
    (
        "rainbow",
        "Gökkuşağı",
        "Tam spektrumda renk akışı",
        ["#FF1428", "#FFD700", "#008000", "#4169E1", "#DA70D6"],
    ),
    (
        "custom",
        "★ Özel Efekt",
        "6 stilden birini seç ve kendi renklerini ekle",
        ["#4169E1", "#DA70D6", "#FFFFFF"],
    ),
]

BASE_STYLE_OPTIONS: List[Tuple[str, str, int]] = [
    ("static", "Sabit", 52),
    ("breathe", "Nefes", 52),
    ("dual", "İki Renk", 60),
    ("supernova", "Süpernova", 72),
    ("nebula", "Nebula", 56),
    ("rainbow", "Akış", 46),
]


def enable_windows_dpi_awareness() -> None:
    """Enable crisp DPI scaling on Windows 10/11 before creating Tk root."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def apply_dark_titlebar(window: tk.Tk) -> None:
    """Apply Windows 11/10 dark titlebar via DwmSetWindowAttribute."""
    if sys.platform != "win32":
        return
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        if not hwnd:
            hwnd = window.winfo_id()
        value = ctypes.c_int(1)
        for attr in (20, 19):
            res = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)
            )
            if res == 0:
                break
    except Exception:
        pass


def rounded_rect_points(x1: float, y1: float, x2: float, y2: float, r: float) -> List[float]:
    """Generate polygon points for a smooth rounded rectangle on a Tk Canvas."""
    r = max(0.0, min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    return [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]


def draw_rounded_rect(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    radius: float = 10.0,
    **kwargs: Any,
) -> int:
    """Draw a smooth rounded rectangle onto a Tk Canvas."""
    pts = rounded_rect_points(x1, y1, x2, y2, radius)
    return canvas.create_polygon(pts, smooth=True, **kwargs)


def blend_hex_with_bg(fg_hex: str, bg_hex: str, alpha: float) -> str:
    """Alpha-blend a foreground hex color over a dark background hex color."""
    fr, fg, fb = hex_to_rgb(fg_hex)
    br, bg, bb = hex_to_rgb(bg_hex)
    a = max(0.0, min(1.0, alpha))
    return rgb_to_hex(
        round(br + (fr - br) * a),
        round(bg + (fg - bg) * a),
        round(bb + (fb - bb) * a),
    )


def safe_accent(hex_color: str) -> str:
    """Return active color if bright enough on dark UI, otherwise fallback vibrant purple."""
    try:
        r, g, b = hex_to_rgb(hex_color)
    except ValueError:
        return FALLBACK_ACCENT
    luminance = 0.299 * r + 0.587 * g + 0.114 * b
    return hex_color.upper() if luminance >= 72 else FALLBACK_ACCENT


class PillButton(tk.Canvas):
    """Sleek rounded pill button rendered smoothly on Canvas."""

    def __init__(
        self,
        parent: tk.Widget,
        text: str,
        command: Callable[[], None],
        width: int = 92,
        height: int = 30,
        bg_parent: str = BG_PANEL,
        fill_normal: str = BG_SURFACE,
        fill_hover: str = BG_HOVER,
        fill_active: str = FALLBACK_ACCENT,
        fg_normal: str = TEXT_MUTED,
        fg_active: str = TEXT_PRIMARY,
        font_spec: Tuple[Any, ...] = (FONT_FAMILY, 8, "bold"),
        radius: int = 9,
        swatch_hex: Optional[str] = None,
    ) -> None:
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=bg_parent,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._text = text
        self._command = command
        self._btn_w = width
        self._btn_h = height
        self._fill_normal = fill_normal
        self._fill_hover = fill_hover
        self._fill_active = fill_active
        self._fg_normal = fg_normal
        self._fg_active = fg_active
        self._font = font_spec
        self._radius = radius
        self._swatch_hex = swatch_hex
        self._active = False
        self._hovered = False

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)
        self._draw()

    def set_active(self, active: bool, accent: Optional[str] = None) -> None:
        changed = (self._active != active) or (accent is not None and accent != self._fill_active)
        self._active = active
        if accent is not None:
            self._fill_active = accent
        if changed:
            self._draw()

    def set_text_and_swatch(self, text: str, swatch_hex: Optional[str] = None) -> None:
        self._text = text
        self._swatch_hex = swatch_hex
        self._draw()

    def _on_enter(self, _e: tk.Event) -> None:
        self._hovered = True
        self._draw()

    def _on_leave(self, _e: tk.Event) -> None:
        self._hovered = False
        self._draw()

    def _on_click(self, _e: tk.Event) -> None:
        self._command()

    def _draw(self) -> None:
        self.delete("all")
        w, h = self._btn_w, self._btn_h
        if self._active:
            bg = blend_hex_with_bg(self._fill_active, BG_PANEL, 0.28)
            outline = self._fill_active
            fg = TEXT_PRIMARY
        elif self._hovered:
            bg = self._fill_hover
            outline = BORDER_STRONG
            fg = TEXT_PRIMARY
        else:
            bg = self._fill_normal
            outline = BORDER_HAIRLINE
            fg = self._fg_normal

        draw_rounded_rect(self, 1, 1, w - 1, h - 1, radius=self._radius, fill=bg, outline=outline, width=1)
        if self._swatch_hex:
            r = 5
            cx = 14
            cy = h / 2.0
            self.create_oval(
                cx - r, cy - r, cx + r, cy + r,
                fill=self._swatch_hex, outline=BORDER_STRONG, width=1
            )
            self.create_text(cx + 12, cy, anchor="w", text=self._text, fill=fg, font=self._font)
        else:
            self.create_text(w / 2.0, h / 2.0, text=self._text, fill=fg, font=self._font)


class PillToggle(tk.Canvas):
    """Smooth modern pill toggle switch for keyboard backlight power."""

    def __init__(
        self,
        parent: tk.Widget,
        on_toggle: Callable[[], None],
        bg_parent: str = BG_APP,
    ) -> None:
        super().__init__(
            parent,
            width=128,
            height=30,
            bg=bg_parent,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._on_toggle = on_toggle
        self._on = True
        self._accent = FALLBACK_ACCENT
        self._hovered = False

        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<Button-1>", lambda _e: self._on_toggle())
        self._draw()

    def set_state(self, on: bool, accent: str) -> None:
        self._on = on
        self._accent = accent
        self._draw()

    def _set_hover(self, hovered: bool) -> None:
        self._hovered = hovered
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        # Label on left, pill track on right
        label = "Işık Açık" if self._on else "Işık Kapalı"
        fg = TEXT_PRIMARY if self._on else TEXT_MUTED
        self.create_text(68, 15, anchor="e", text=label, fill=fg, font=(FONT_FAMILY, 9, "bold"))

        tx1, ty1, tx2, ty2 = 76, 4, 124, 26
        track_fill = self._accent if self._on else (BG_HOVER if self._hovered else BG_SURFACE)
        track_out = self._accent if self._on else BORDER_STRONG
        draw_rounded_rect(self, tx1, ty1, tx2, ty2, radius=11, fill=track_fill, outline=track_out, width=1)

        kx = 113 if self._on else 87
        ky = 15
        kr = 8
        knob_fill = contrasting_text_color(self._accent) if self._on else "#9AA3B8"
        if knob_fill == "#0E1018":
            knob_fill = "#12141E"
        else:
            knob_fill = "#FFFFFF"
        self.create_oval(kx - kr, ky - kr, kx + kr, ky + kr, fill=knob_fill, outline="")


class SegmentedControl(tk.Canvas):
    """Sleek 3-segment studio tab switcher."""

    def __init__(
        self,
        parent: tk.Widget,
        tabs: List[Tuple[str, str]],
        on_select: Callable[[str], None],
        width: int = 390,
        height: int = 36,
    ) -> None:
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=BG_APP,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._tabs = tabs
        self._on_select = on_select
        self._seg_w = width
        self._seg_h = height
        self._active_key = tabs[0][0]
        self._hover_idx: Optional[int] = None
        self._accent = FALLBACK_ACCENT

        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)
        self._draw()

    def set_active(self, key: str, accent: Optional[str] = None) -> None:
        self._active_key = key
        if accent is not None:
            self._accent = accent
        self._draw()

    def _idx_from_x(self, x: float) -> int:
        seg_w = self._seg_w / max(1, len(self._tabs))
        return max(0, min(len(self._tabs) - 1, int(x / seg_w)))

    def _on_motion(self, event: tk.Event) -> None:
        idx = self._idx_from_x(event.x)
        if idx != self._hover_idx:
            self._hover_idx = idx
            self._draw()

    def _on_leave(self, _e: tk.Event) -> None:
        self._hover_idx = None
        self._draw()

    def _on_click(self, event: tk.Event) -> None:
        idx = self._idx_from_x(event.x)
        key = self._tabs[idx][0]
        if key != self._active_key:
            self._active_key = key
            self._draw()
            self._on_select(key)

    def _draw(self) -> None:
        self.delete("all")
        w, h = self._seg_w, self._seg_h
        draw_rounded_rect(self, 1, 1, w - 1, h - 1, radius=12, fill=BG_PANEL, outline=BORDER_HAIRLINE, width=1)

        n = len(self._tabs)
        seg_w = (w - 8) / n
        for idx, (key, label) in enumerate(self._tabs):
            x1 = 4 + idx * seg_w
            x2 = x1 + seg_w
            active = key == self._active_key
            hovered = idx == self._hover_idx

            if active:
                fill = blend_hex_with_bg(self._accent, BG_SURFACE, 0.25)
                draw_rounded_rect(
                    self, x1 + 1, 4, x2 - 1, h - 4, radius=9,
                    fill=fill, outline=self._accent, width=1
                )
                fg = TEXT_PRIMARY
            elif hovered:
                draw_rounded_rect(
                    self, x1 + 1, 4, x2 - 1, h - 4, radius=9,
                    fill=BG_SURFACE, outline="", width=0
                )
                fg = TEXT_PRIMARY
            else:
                fg = TEXT_MUTED

            self.create_text((x1 + x2) / 2.0, h / 2.0, text=label, fill=fg, font=(FONT_FAMILY, 9, "bold"))


class ModernSlider(tk.Canvas):
    """Refined horizontal studio slider rendered on a Canvas."""

    def __init__(
        self,
        parent: tk.Widget,
        min_val: int = 0,
        max_val: int = 100,
        initial: int = 0,
        fill_color: str = FALLBACK_ACCENT,
        on_change: Optional[Callable[[int, bool], None]] = None,
        height: int = 24,
        bg_color: str = BG_PANEL,
    ) -> None:
        super().__init__(
            parent,
            height=height,
            bg=bg_color,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.min_val = min_val
        self.max_val = max_val
        self._value = max(min_val, min(max_val, int(initial)))
        self.fill_color = fill_color
        self.on_change = on_change
        self._pad_x = 10

        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def get(self) -> int:
        return self._value

    def set(self, val: int) -> None:
        clamped = max(self.min_val, min(self.max_val, int(round(val))))
        if clamped != self._value:
            self._value = clamped
            self._redraw()

    def set_fill_color(self, color: str) -> None:
        if color != self.fill_color:
            self.fill_color = color
            self._redraw()

    def _x_to_value(self, x: float) -> int:
        w = max(1, self.winfo_width())
        usable = max(1, w - 2 * self._pad_x)
        ratio = max(0.0, min(1.0, (x - self._pad_x) / usable))
        return int(round(self.min_val + ratio * (self.max_val - self.min_val)))

    def _on_press(self, event: tk.Event) -> None:
        self._update_from_x(event.x, final=False)

    def _on_drag(self, event: tk.Event) -> None:
        self._update_from_x(event.x, final=False)

    def _on_release(self, event: tk.Event) -> None:
        self._update_from_x(event.x, final=True)

    def _update_from_x(self, x: float, final: bool) -> None:
        new_val = self._x_to_value(x)
        changed = new_val != self._value
        self._value = new_val
        if changed:
            self._redraw()
        if self.on_change and (changed or final):
            self.on_change(self._value, final)

    def _redraw(self) -> None:
        self.delete("all")
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2 * self._pad_x or h <= 4:
            return

        cy = h / 2.0
        x_start = self._pad_x
        x_end = w - self._pad_x
        span = max(1.0, float(self.max_val - self.min_val))
        ratio = (self._value - self.min_val) / span
        thumb_x = x_start + ratio * (x_end - x_start)

        self.create_line(x_start, cy, x_end, cy, fill="#22273B", width=6, capstyle=tk.ROUND)
        if thumb_x > x_start + 1:
            self.create_line(x_start, cy, thumb_x, cy, fill=self.fill_color, width=6, capstyle=tk.ROUND)

        r = 7
        self.create_oval(
            thumb_x - r - 2, cy - r - 2, thumb_x + r + 2, cy + r + 2,
            fill=BG_PANEL, outline=""
        )
        self.create_oval(
            thumb_x - r, cy - r, thumb_x + r, cy + r,
            fill="#F8FAFC", outline=self.fill_color, width=2
        )


class HeroKeyboardCard(tk.Frame):
    """Full-width laptop keyboard visualizer with live RGB ambient glow."""

    def __init__(self, parent: tk.Widget) -> None:
        super().__init__(
            parent,
            bg=BG_PANEL,
            highlightbackground=BORDER_HAIRLINE,
            highlightthickness=1,
        )
        self.canvas = tk.Canvas(
            self,
            height=110,
            bg=BG_PANEL,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill="x", padx=12, pady=(8, 2))

        # Bottom readout strip inside hero card
        bar = tk.Frame(self, bg=BG_PANEL)
        bar.pack(fill="x", padx=16, pady=(0, 8))

        self.orb_canvas = tk.Canvas(bar, width=18, height=18, bg=BG_PANEL, highlightthickness=0, bd=0)
        self.orb_canvas.pack(side="left", padx=(0, 8))
        self._orb_id = self.orb_canvas.create_oval(2, 2, 16, 16, fill="#4B0082", outline=BORDER_STRONG, width=1)

        self.name_lbl = tk.Label(
            bar,
            text="Koyu Mor",
            bg=BG_PANEL,
            fg=TEXT_PRIMARY,
            font=(FONT_FAMILY, 11, "bold"),
            anchor="w",
        )
        self.name_lbl.pack(side="left")

        self.meta_lbl = tk.Label(
            bar,
            text="•  #4B0082  •  RGB(75, 0, 130)",
            bg=BG_PANEL,
            fg=TEXT_MUTED,
            font=("Consolas", 9),
            anchor="w",
        )
        self.meta_lbl.pack(side="left", padx=(8, 0))

        self.mode_badge = tk.Label(
            bar,
            text="Sabit Renk",
            bg=BG_SURFACE,
            fg=TEXT_PRIMARY,
            font=(FONT_FAMILY, 8, "bold"),
            padx=10,
            pady=3,
        )
        self.mode_badge.pack(side="right")

        self._halo_ids: List[int] = []
        self._chassis_id: Optional[int] = None
        self._key_ids: List[int] = []
        self._current_hex = "#4B0082"
        self._current_pct = 100
        self._current_power = True

        self.canvas.bind("<Configure>", lambda _e: self._rebuild_geometry())

    def _rebuild_geometry(self) -> None:
        self.canvas.delete("all")
        self._halo_ids.clear()
        self._key_ids.clear()

        w = self.canvas.winfo_width()
        h = self.canvas.winfo_height()
        if w < 120 or h < 40:
            return

        # Centered realistic 17.3" laptop keyboard silhouette (Main block + Numpad)
        kb_w = min(w - 24, 740)
        kb_h = h - 12
        x0 = (w - kb_w) / 2.0
        y0 = 6.0
        x1 = x0 + kb_w
        y1 = y0 + kb_h

        # Soft ambient glow layers around chassis
        for inset in (-4, -1):
            hid = draw_rounded_rect(
                self.canvas,
                x0 + inset, y0 + inset, x1 - inset, y1 - inset,
                radius=12, fill="", outline="#4B0082", width=1
            )
            self._halo_ids.append(hid)

        self._chassis_id = draw_rounded_rect(
            self.canvas, x0, y0, x1, y1, radius=10, fill="#0D0F18", outline="#282E46", width=1
        )

        # Two blocks: Main keyboard (76% width) + Numpad (21.5% width)
        inner_x = x0 + 10
        inner_y = y0 + 9
        inner_w = kb_w - 20
        inner_h = kb_h - 18

        main_w = inner_w * 0.765
        gap_blocks = inner_w * 0.025
        num_x = inner_x + main_w + gap_blocks
        num_w = inner_w - main_w - gap_blocks

        main_rows = [
            [1.0] * 15,
            [1.0] * 13 + [1.8],
            [1.45] + [1.0] * 12 + [1.35],
            [1.75] + [1.0] * 11 + [2.05],
            [2.2] + [1.0] * 10 + [2.6],
            [1.25, 1.15, 1.25, 5.8, 1.2, 1.15, 1.15, 1.15, 1.15],
        ]
        num_rows = [
            [1.0] * 4,
            [1.0] * 4,
            [1.0] * 4,
            [1.0] * 4,
            [1.0] * 4,
            [2.05, 1.0, 1.0],
        ]

        row_gap = 3.0
        key_gap = 2.6
        row_h = (inner_h - (len(main_rows) - 1) * row_gap) / len(main_rows)

        for block_x, block_w, rows in (
            (inner_x, main_w, main_rows),
            (num_x, num_w, num_rows),
        ):
            y = inner_y
            for row in rows:
                total_units = sum(row)
                total_gaps = (len(row) - 1) * key_gap
                unit_w = (block_w - total_gaps) / total_units
                x = block_x
                for unit in row:
                    kw = unit * unit_w
                    kid = self.canvas.create_rectangle(
                        x, y, x + kw, y + row_h,
                        fill="#161926", outline="#4B0082", width=1
                    )
                    self._key_ids.append(kid)
                    x += kw + key_gap
                y += row_h + row_gap

        self.update_visuals(self._current_hex, self._current_pct, self._current_power)

    def update_visuals(
        self,
        hex_color: str,
        brightness_pct: int,
        power_on: bool,
        display_name: Optional[str] = None,
        mode_label: Optional[str] = None,
    ) -> None:
        self._current_hex = hex_color
        self._current_pct = brightness_pct
        self._current_power = power_on

        if not power_on or brightness_pct <= 0:
            key_outline = "#22273A"
            key_fill = "#131622"
            halo_outer = "#191D2C"
            halo_inner = "#23283C"
            chassis_out = "#1F2437"
            orb_fill = "#1D2130"
        else:
            factor = 0.25 + 0.75 * (max(0, min(100, brightness_pct)) / 100.0)
            key_outline = blend_hex_with_bg(hex_color, "#1A1E2E", factor)
            key_fill = blend_hex_with_bg(hex_color, "#121520", 0.24 * factor)
            halo_outer = blend_hex_with_bg(hex_color, BG_PANEL, 0.22 * factor)
            halo_inner = blend_hex_with_bg(hex_color, BG_PANEL, 0.50 * factor)
            chassis_out = blend_hex_with_bg(hex_color, "#161927", 0.65 * factor)
            orb_fill = hex_color

        for idx, hid in enumerate(self._halo_ids):
            self.canvas.itemconfigure(hid, outline=halo_outer if idx == 0 else halo_inner)
        if self._chassis_id is not None:
            self.canvas.itemconfigure(self._chassis_id, outline=chassis_out)
        for kid in self._key_ids:
            self.canvas.itemconfigure(kid, fill=key_fill, outline=key_outline)

        self.orb_canvas.itemconfigure(self._orb_id, fill=orb_fill)

        if display_name is not None:
            self.name_lbl.configure(text=display_name)
        r, g, b = hex_to_rgb(hex_color)
        self.meta_lbl.configure(text=f"•  {hex_color.upper()}  •  RGB({r}, {g}, {b})")
        if mode_label is not None:
            self.mode_badge.configure(text=mode_label)


class ColorOrbTile(tk.Canvas):
    """Classy minimalist color card with luminous orb, Turkish name, and HEX caption."""

    def __init__(
        self,
        parent: tk.Widget,
        item: Dict[str, str],
        selected: bool,
        on_select: Callable[[Dict[str, str]], None],
        on_delete: Optional[Callable[[Dict[str, str]], None]] = None,
        is_studio_tile: bool = False,
        height: int = 58,
    ) -> None:
        super().__init__(
            parent,
            height=height,
            bg=BG_APP,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.item = item
        self.selected = selected
        self.on_select = on_select
        self.on_delete = on_delete
        self.is_studio_tile = is_studio_tile
        self._hovered = False
        self._del_bounds: Optional[Tuple[int, int, int, int]] = None

        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)

    def _on_click(self, event: tk.Event) -> None:
        if self._del_bounds is not None and self.on_delete is not None:
            x1, y1, x2, y2 = self._del_bounds
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                self.on_delete(self.item)
                return
        self.on_select(self.item)

    def set_selected(self, selected: bool) -> None:
        if self.selected != selected:
            self.selected = selected
            self._draw()

    def _on_enter(self, _e: tk.Event) -> None:
        self._hovered = True
        self._draw()

    def _on_leave(self, _e: tk.Event) -> None:
        self._hovered = False
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        w = self.winfo_width()
        h = self.winfo_height()
        if w < 40 or h < 30:
            return

        if self.is_studio_tile:
            bg = BG_HOVER if self._hovered else BG_PANEL
            outline = BORDER_STRONG if self._hovered else BORDER_HAIRLINE
            draw_rounded_rect(
                self, 2, 2, w - 2, h - 2, radius=12, fill=bg, outline=outline, width=1
            )
            cx = w / 2.0
            cy = 24.0
            r = 12.0
            self.create_oval(
                cx - r, cy - r, cx + r, cy + r,
                fill=BG_SURFACE, outline=FALLBACK_ACCENT, width=1.5
            )
            self.create_text(cx, cy - 0.5, text="+", fill=TEXT_PRIMARY, font=(FONT_FAMILY, 12, "bold"))
            self.create_text(
                cx, 48, text="Özel Renk", fill=TEXT_PRIMARY, font=(FONT_FAMILY, 9, "bold")
            )
            self.create_text(
                cx, 63, text="Stüdyoyu Aç", fill=TEXT_MUTED, font=(FONT_FAMILY, 7)
            )
            return

        hex_col = self.item["hex"].upper()
        accent = safe_accent(hex_col)
        bg = BG_HOVER if self._hovered else (
            blend_hex_with_bg(accent, BG_PANEL, 0.14) if self.selected else BG_PANEL
        )
        outline = accent if self.selected else (BORDER_STRONG if self._hovered else BORDER_HAIRLINE)
        out_w = 2 if self.selected else 1

        draw_rounded_rect(self, 2, 2, w - 2, h - 2, radius=12, fill=bg, outline=outline, width=out_w)

        cx = w / 2.0
        cy = 17.0
        r = 9.0

        # Subtle outer halo on active or hover
        if self.selected or self._hovered:
            halo_col = blend_hex_with_bg(accent, BG_PANEL, 0.45)
            self.create_oval(
                cx - r - 3.5, cy - r - 3.5, cx + r + 3.5, cy + r + 3.5,
                fill="", outline=halo_col, width=2
            )

        # Ensure very dark/bright orbs keep a subtle visible rim
        r_ch, g_ch, b_ch = hex_to_rgb(hex_col)
        lum = 0.299 * r_ch + 0.587 * g_ch + 0.114 * b_ch
        orb_rim = "#3A425E" if lum < 40 else ("#CBD5E1" if lum > 230 else "")
        self.create_oval(
            cx - r, cy - r, cx + r, cy + r,
            fill=hex_col, outline=orb_rim, width=1 if orb_rim else 0
        )

        if self.selected:
            dot_col = contrasting_text_color(hex_col)
            self.create_oval(cx - 3.0, cy - 3.0, cx + 3.0, cy + 3.0, fill=dot_col, outline="")

        self.create_text(
            cx, 36, text=self.item["name"], fill=TEXT_PRIMARY, font=(FONT_FAMILY, 8, "bold")
        )
        self.create_text(
            cx, 49, text=hex_col, fill=TEXT_DIM if not self.selected else TEXT_MUTED, font=("Consolas", 7)
        )

        if self.on_delete is not None:
            bx1, by1, bx2, by2 = w - 19, 5, w - 5, 19
            self._del_bounds = (bx1, by1, bx2, by2)
            self.create_oval(bx1, by1, bx2, by2, fill=BG_SURFACE, outline=BORDER_STRONG, width=1)
            self.create_text(
                (bx1 + bx2) / 2.0, (by1 + by2) / 2.0 - 0.5,
                text="×", fill=TEXT_MUTED, font=(FONT_FAMILY, 8, "bold")
            )
        else:
            self._del_bounds = None


class FavoriteChip(tk.Canvas):
    """Compact removable favorite pill chip."""

    def __init__(
        self,
        parent: tk.Widget,
        fav: Dict[str, str],
        selected: bool,
        on_select: Callable[[Dict[str, str]], None],
        on_delete: Callable[[Dict[str, str]], None],
        bg_parent: str = BG_APP,
        fill_normal: str = BG_PANEL,
    ) -> None:
        name = fav["name"]
        disp = name if len(name) <= 12 else name[:11] + "…"
        w = max(84, 44 + len(disp) * 7)
        super().__init__(
            parent,
            width=w,
            height=24,
            bg=bg_parent,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._fav = fav
        self._disp = disp
        self._chip_w = w
        self._selected = selected
        self._on_select = on_select
        self._on_delete = on_delete
        self._fill_normal = fill_normal
        self._hovered = False
        self._del_box = (w - 19, 3, w - 3, 21)

        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<Button-1>", self._on_click)
        self._draw()

    def _set_hover(self, hovered: bool) -> None:
        self._hovered = hovered
        self._draw()

    def _on_click(self, event: tk.Event) -> None:
        x1, y1, x2, y2 = self._del_box
        if x1 <= event.x <= x2 and y1 <= event.y <= y2:
            self._on_delete(self._fav)
            return
        self._on_select(self._fav)

    def _draw(self) -> None:
        self.delete("all")
        w = self._chip_w
        accent = safe_accent(self._fav["hex"])
        bg = BG_HOVER if self._hovered else self._fill_normal
        outline = accent if self._selected else (BORDER_STRONG if self._hovered else BORDER_HAIRLINE)
        draw_rounded_rect(self, 1, 1, w - 1, 23, radius=11, fill=bg, outline=outline, width=1)
        self.create_oval(7, 7, 17, 17, fill=self._fav["hex"], outline=BORDER_STRONG, width=1)
        self.create_text(22, 12, anchor="w", text=self._disp, fill=TEXT_PRIMARY, font=(FONT_FAMILY, 8, "bold"))
        self.create_text(w - 10, 11.5, text="×", fill=TEXT_MUTED, font=(FONT_FAMILY, 9, "bold"))


class ColorSpectrumPad(tk.Frame):
    """Interactive 2D Saturation/Value color square + Rainbow Hue bar using Tk PhotoImage."""

    SV_BASE_W = 104
    SV_BASE_H = 72
    SCALE = 2  # Rendered size: 208 x 144

    def __init__(
        self,
        parent: tk.Widget,
        initial_hex: str,
        on_color_pick: Callable[[str, bool], None],
    ) -> None:
        super().__init__(parent, bg=BG_PANEL)
        self._on_color_pick = on_color_pick

        r, g, b = hex_to_rgb(initial_hex)
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        self._hue = h
        self._sat = s
        self._val = v
        self._rendered_hue: Optional[float] = None

        w = self.SV_BASE_W * self.SCALE
        h_px = self.SV_BASE_H * self.SCALE

        self.sv_canvas = tk.Canvas(
            self, width=w, height=h_px, bg=BG_INPUT, highlightthickness=1,
            highlightbackground=BORDER_STRONG, bd=0, cursor="crosshair"
        )
        self.sv_canvas.pack(pady=(0, 8))

        self._sv_photo = tk.PhotoImage(width=self.SV_BASE_W, height=self.SV_BASE_H)
        self._sv_zoomed: Optional[tk.PhotoImage] = None
        self._sv_img_id = self.sv_canvas.create_image(0, 0, anchor="nw")
        self._cursor_outer = self.sv_canvas.create_oval(0, 0, 12, 12, outline="#FFFFFF", width=2)
        self._cursor_inner = self.sv_canvas.create_oval(1, 1, 11, 11, outline="#08090E", width=1)

        self.hue_canvas = tk.Canvas(
            self, width=w, height=16, bg=BG_INPUT, highlightthickness=1,
            highlightbackground=BORDER_STRONG, bd=0, cursor="hand2"
        )
        self.hue_canvas.pack()

        self._hue_photo = self._build_hue_photo()
        self.hue_canvas.create_image(0, 0, anchor="nw", image=self._hue_photo)
        self._hue_thumb = self.hue_canvas.create_rectangle(
            0, 0, 5, 16, fill="", outline="#FFFFFF", width=2
        )

        self.sv_canvas.bind("<Button-1>", lambda e: self._pick_sv(e.x, e.y, final=False))
        self.sv_canvas.bind("<B1-Motion>", lambda e: self._pick_sv(e.x, e.y, final=False))
        self.sv_canvas.bind("<ButtonRelease-1>", lambda e: self._pick_sv(e.x, e.y, final=True))

        self.hue_canvas.bind("<Button-1>", lambda e: self._pick_hue(e.x, final=False))
        self.hue_canvas.bind("<B1-Motion>", lambda e: self._pick_hue(e.x, final=False))
        self.hue_canvas.bind("<ButtonRelease-1>", lambda e: self._pick_hue(e.x, final=True))

        self._render_sv_for_hue(force=True)
        self._update_cursors()

    def _build_hue_photo(self) -> tk.PhotoImage:
        w = self.SV_BASE_W * self.SCALE
        row_cols: List[str] = []
        for x in range(w):
            rf, gf, bf = colorsys.hsv_to_rgb(x / max(1, w - 1), 1.0, 1.0)
            row_cols.append(f"#{round(rf * 255):02x}{round(gf * 255):02x}{round(bf * 255):02x}")
        line = "{" + " ".join(row_cols) + "}"
        img = tk.PhotoImage(width=w, height=16)
        img.put(" ".join([line] * 16))
        return img

    def _render_sv_for_hue(self, force: bool = False) -> None:
        if not force and self._rendered_hue is not None and abs(self._rendered_hue - self._hue) < 0.004:
            return
        self._rendered_hue = self._hue
        hr, hg, hb = colorsys.hsv_to_rgb(self._hue, 1.0, 1.0)

        rows: List[str] = []
        bw = self.SV_BASE_W
        bh = self.SV_BASE_H
        for y in range(bh):
            v = 1.0 - (y / (bh - 1))
            cols: List[str] = []
            for x in range(bw):
                s = x / (bw - 1)
                # Fast HSV-to-RGB via linear lerp from white to pure hue scaled by v
                r = round(255 * v * (1.0 - s + s * hr))
                g = round(255 * v * (1.0 - s + s * hg))
                b = round(255 * v * (1.0 - s + s * hb))
                cols.append(f"#{r:02x}{g:02x}{b:02x}")
            rows.append("{" + " ".join(cols) + "}")

        self._sv_photo.put(" ".join(rows))
        self._sv_zoomed = self._sv_photo.zoom(self.SCALE, self.SCALE)
        self.sv_canvas.itemconfigure(self._sv_img_id, image=self._sv_zoomed)

    def _update_cursors(self) -> None:
        w = self.SV_BASE_W * self.SCALE
        h = self.SV_BASE_H * self.SCALE
        cx = max(4, min(w - 4, self._sat * (w - 1)))
        cy = max(4, min(h - 4, (1.0 - self._val) * (h - 1)))
        self.sv_canvas.coords(self._cursor_outer, cx - 6, cy - 6, cx + 6, cy + 6)
        self.sv_canvas.coords(self._cursor_inner, cx - 5, cy - 5, cx + 5, cy + 5)

        hx = max(2, min(w - 3, self._hue * (w - 1)))
        self.hue_canvas.coords(self._hue_thumb, hx - 2, 1, hx + 3, 15)

    def set_hex(self, hex_color: str) -> None:
        r, g, b = hex_to_rgb(hex_color)
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        if s > 0.02 and v > 0.02:
            self._hue = h
        self._sat = s
        self._val = v
        self._render_sv_for_hue()
        self._update_cursors()

    def _pick_sv(self, x: float, y: float, final: bool) -> None:
        w = self.SV_BASE_W * self.SCALE
        h = self.SV_BASE_H * self.SCALE
        self._sat = max(0.0, min(1.0, x / max(1, w - 1)))
        self._val = max(0.0, min(1.0, 1.0 - y / max(1, h - 1)))
        self._update_cursors()
        rf, gf, bf = colorsys.hsv_to_rgb(self._hue, self._sat, self._val)
        self._on_color_pick(rgb_to_hex(round(rf * 255), round(gf * 255), round(bf * 255)), final)

    def _pick_hue(self, x: float, final: bool) -> None:
        w = self.SV_BASE_W * self.SCALE
        self._hue = max(0.0, min(1.0, x / max(1, w - 1)))
        self._render_sv_for_hue()
        self._update_cursors()
        rf, gf, bf = colorsys.hsv_to_rgb(self._hue, self._sat, self._val)
        self._on_color_pick(rgb_to_hex(round(rf * 255), round(gf * 255), round(bf * 255)), final)


class EffectCard(tk.Canvas):
    """Sleek rounded effect selection card with mini color-spectrum preview bar."""

    def __init__(
        self,
        parent: tk.Widget,
        mode_key: str,
        title: str,
        subtitle: str,
        stops: List[str],
        selected: bool,
        on_select: Callable[[str], None],
        height: int = 84,
    ) -> None:
        super().__init__(
            parent,
            height=height,
            bg=BG_APP,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.mode_key = mode_key
        self._title = title
        self._subtitle = subtitle
        self._stops = stops
        self._selected = selected
        self._on_select = on_select
        self._hovered = False
        self._accent = FALLBACK_ACCENT

        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<Button-1>", lambda _e: self._on_select(self.mode_key))

    def set_selected(self, selected: bool, accent: Optional[str] = None) -> None:
        changed = (self._selected != selected) or (accent is not None and accent != self._accent)
        self._selected = selected
        if accent is not None:
            self._accent = accent
        if changed:
            self._draw()

    def set_stops(self, stops: List[str]) -> None:
        clean = [s.upper() for s in stops] if stops else ["#4169E1"]
        if clean != self._stops:
            self._stops = clean
            self._draw()

    def _set_hover(self, hovered: bool) -> None:
        self._hovered = hovered
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        w = self.winfo_width()
        h = self.winfo_height()
        if w < 60 or h < 40:
            return

        bg = BG_HOVER if self._hovered else (
            blend_hex_with_bg(self._accent, BG_PANEL, 0.16) if self._selected else BG_PANEL
        )
        outline = self._accent if self._selected else (BORDER_STRONG if self._hovered else BORDER_HAIRLINE)
        out_w = 2 if self._selected else 1

        draw_rounded_rect(self, 2, 2, w - 2, h - 2, radius=12, fill=bg, outline=outline, width=out_w)

        # Mini gradient bar at top of card
        bar_x1, bar_y1, bar_x2, bar_y2 = 12, 10, w - 12, 16
        bar_w = max(10, bar_x2 - bar_x1)
        if len(self._stops) == 1:
            draw_rounded_rect(
                self, bar_x1, bar_y1, bar_x2, bar_y2, radius=3,
                fill=self._stops[0], outline=""
            )
        else:
            segs = 18
            seg_w = bar_w / segs
            for i in range(segs):
                t = i / max(1, segs - 1)
                pos = t * (len(self._stops) - 1)
                idx = min(len(self._stops) - 2, int(pos))
                frac = pos - idx
                r0, g0, b0 = hex_to_rgb(self._stops[idx])
                r1, g1, b1 = hex_to_rgb(self._stops[idx + 1])
                col = rgb_to_hex(
                    round(r0 + (r1 - r0) * frac),
                    round(g0 + (g1 - g0) * frac),
                    round(b0 + (b1 - b0) * frac),
                )
                sx1 = bar_x1 + i * seg_w
                sx2 = bar_x1 + (i + 1) * seg_w + 0.6
                self.create_rectangle(sx1, bar_y1, sx2, bar_y2, fill=col, outline="")

        self.create_text(
            12, 31, anchor="w", text=self._title, fill=TEXT_PRIMARY, font=(FONT_FAMILY, 9, "bold")
        )
        self.create_text(
            12, 48, anchor="w", text=self._subtitle, fill=TEXT_MUTED, font=(FONT_FAMILY, 7)
        )


class MonsterRGBApp:
    """Obsidian Studio desktop app for Clevo DCHU RGB keyboards."""

    def __init__(
        self,
        root: tk.Tk,
        controller: ClevoRGBController,
        config_mgr: ConfigManager,
        enable_tray: Optional[bool] = None,
    ) -> None:
        self.root = root
        self.controller = controller
        self.config_mgr = config_mgr
        self.config = self.config_mgr.load()
        self.enable_tray: bool = (not controller.dry_run) if enable_tray is None else bool(enable_tray)
        self.device_model: str = detect_system_model()
        self.window_title: str = f"{self.device_model} — RGB Studio"

        self.active_hex: str = self.config["color"]
        self.secondary_hex: str = self.config["secondary_color"]
        self.brightness_pct: int = int(self.config["brightness"])
        self.power_on: bool = bool(self.config["power"])
        self.mode: str = str(self.config["mode"])
        self.speed: int = int(self.config["speed"])
        self.favorites: List[Dict[str, str]] = list(self.config["favorites"])
        self.custom_effect_base: str = str(self.config["custom_effect_base"])
        self.custom_effect_colors: List[str] = list(self.config["custom_effect_colors"])

        self.active_tab: str = "colors"
        self._anim_after_id: Optional[str] = None
        self._anim_phase: float = 0.0
        self._orb_tiles: List[ColorOrbTile] = []
        self._effect_cards: Dict[str, EffectCard] = {}
        self._base_style_pills: Dict[str, PillButton] = {}
        self._bright_pills: Dict[int, PillButton] = {}
        self._tab_frames: Dict[str, tk.Frame] = {}
        self.tray: Optional[SystemTrayIcon] = None
        self._tray_notified: bool = False
        self._is_exiting: bool = False

        self._configure_window()
        self._build_ui()
        self._sync_ui_from_state()
        self._apply_initial_hardware_state()
        self._start_tray_if_enabled()
        self._update_animation_loop()

    def _configure_window(self) -> None:
        self.root.title(self.window_title)
        self.root.geometry("860x660")
        self.root.minsize(780, 610)
        self.root.configure(bg=BG_APP)
        ico_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico")
        try:
            ensure_app_icon(ico_path)
            self.root.iconbitmap(ico_path)
        except Exception:
            pass
        apply_dark_titlebar(self.root)
        self.root.protocol("WM_DELETE_WINDOW", self._on_window_close_button)
        self.root.bind("<Control-q>", lambda _e: self._exit_completely())
        self.root.bind("<Control-Q>", lambda _e: self._exit_completely())

    def _start_tray_if_enabled(self) -> None:
        if not self.enable_tray or sys.platform != "win32":
            return
        ico_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico")
        try:
            ensure_app_icon(ico_path)
            self.tray = SystemTrayIcon(
                tooltip=self.window_title,
                icon_path=ico_path,
                on_show=lambda: self._dispatch_ui(self._restore_from_tray),
                on_toggle_power=lambda: self._dispatch_ui(self._toggle_power),
                on_exit=lambda: self._dispatch_ui(self._exit_completely),
                get_power_state=lambda: self.power_on,
            )
            self.tray.start()
        except Exception:
            self.tray = None

    def _dispatch_ui(self, fn: Callable[[], None]) -> None:
        if self._is_exiting:
            return
        try:
            self.root.after(0, fn)
        except tk.TclError:
            pass

    def _hide_to_tray(self) -> None:
        self._save_config()
        self.root.withdraw()
        if self.tray and self.tray.running and not self._tray_notified:
            self._tray_notified = True
            self.tray.show_balloon(
                "Monster RGB arka planda",
                "Uygulama saat yanındaki sistem tepsisinde çalışıyor. Açmak veya çıkmak için simgeye tıkla.",
            )

    def _restore_from_tray(self) -> None:
        if self._is_exiting:
            return
        self.root.deiconify()
        try:
            self.root.state("normal")
        except tk.TclError:
            pass
        self.root.lift()
        try:
            self.root.focus_force()
        except tk.TclError:
            pass
        self._sync_ui_from_state(sync_spectrum=False)

    def _on_window_close_button(self) -> None:
        if self.tray is not None and self.tray.running:
            self._hide_to_tray()
        else:
            self._exit_completely()

    def _exit_completely(self) -> None:
        if self._is_exiting:
            return
        self._is_exiting = True
        if self._anim_after_id is not None:
            try:
                self.root.after_cancel(self._anim_after_id)
            except tk.TclError:
                pass
            self._anim_after_id = None
        if self.tray is not None:
            self.tray.stop()
            self.tray = None
        self._save_config()
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def _build_ui(self) -> None:
        root_pad = tk.Frame(self.root, bg=BG_APP)
        root_pad.pack(fill="both", expand=True, padx=20, pady=(12, 14))

        self._build_top_bar(root_pad)

        self.hero = HeroKeyboardCard(root_pad)
        self.hero.pack(fill="x", pady=(10, 10))

        # Centered 3-tab Segmented Control
        seg_wrap = tk.Frame(root_pad, bg=BG_APP)
        seg_wrap.pack(fill="x", pady=(0, 10))
        self.seg_control = SegmentedControl(
            seg_wrap,
            tabs=[("colors", "Renkler"), ("studio", "Özel Renk"), ("effects", "Efektler")],
            on_select=self._switch_tab,
            width=390,
            height=36,
        )
        self.seg_control.pack(anchor="center")

        # Swappable Content Deck
        self.deck = tk.Frame(root_pad, bg=BG_APP)
        self.deck.pack(fill="both", expand=True)

        self._tab_frames["colors"] = self._build_colors_tab(self.deck)
        self._tab_frames["studio"] = self._build_studio_tab(self.deck)
        self._tab_frames["effects"] = self._build_effects_tab(self.deck)

        self._show_tab("colors")
        self._build_bottom_dock(root_pad)

    def _build_top_bar(self, parent: tk.Widget) -> None:
        top = tk.Frame(parent, bg=BG_APP)
        top.pack(fill="x")

        left = tk.Frame(top, bg=BG_APP)
        left.pack(side="left")

        dot_col = STATUS_WARN if self.controller.dry_run else (
            STATUS_OK if self.controller.connected else STATUS_ERR
        )
        tk.Label(
            left, text="●", bg=BG_APP, fg=dot_col, font=(FONT_FAMILY, 10)
        ).pack(side="left", padx=(0, 6))

        tk.Label(
            left,
            text=self.device_model,
            bg=BG_APP,
            fg=TEXT_PRIMARY,
            font=(FONT_FAMILY, 12, "bold"),
        ).pack(side="left")

        tk.Label(
            left,
            text="RGB STUDIO • TEK BÖLGE",
            bg=BG_SURFACE,
            fg=TEXT_MUTED,
            font=(FONT_FAMILY, 7, "bold"),
            padx=9,
            pady=3,
        ).pack(side="left", padx=(10, 0))

        self.power_toggle = PillToggle(top, on_toggle=self._toggle_power, bg_parent=BG_APP)
        self.power_toggle.pack(side="right")

    def _build_colors_tab(self, parent: tk.Widget) -> tk.Frame:
        frame = tk.Frame(parent, bg=BG_APP)

        scroll_shell = tk.Frame(frame, bg=BG_APP)
        scroll_shell.pack(fill="both", expand=True)

        self.colors_canvas = tk.Canvas(
            scroll_shell,
            bg=BG_APP,
            height=268,
            highlightthickness=0,
            bd=0,
        )
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Dark.Vertical.TScrollbar",
            background=BG_SURFACE,
            troughcolor=BG_APP,
            bordercolor=BG_APP,
            arrowcolor=TEXT_MUTED,
            darkcolor=BG_SURFACE,
            lightcolor=BG_SURFACE,
        )
        self.colors_scroll = ttk.Scrollbar(
            scroll_shell,
            orient="vertical",
            command=self.colors_canvas.yview,
            style="Dark.Vertical.TScrollbar",
        )
        self.colors_canvas.configure(yscrollcommand=self.colors_scroll.set)
        self.colors_canvas.pack(side="left", fill="both", expand=True)

        self.colors_inner = tk.Frame(self.colors_canvas, bg=BG_APP)
        self._colors_win_id = self.colors_canvas.create_window(
            (0, 0), window=self.colors_inner, anchor="nw"
        )
        for c in range(5):
            self.colors_inner.grid_columnconfigure(c, weight=1, uniform="col_orb")

        self.colors_inner.bind(
            "<Configure>",
            lambda _e: self.colors_canvas.configure(scrollregion=self.colors_canvas.bbox("all")),
        )
        self.colors_canvas.bind(
            "<Configure>",
            lambda e: self.colors_canvas.itemconfigure(self._colors_win_id, width=e.width),
        )
        self.root.bind_all("<MouseWheel>", self._on_colors_mousewheel)

        self._rebuild_colors_grid()
        return frame

    def _on_colors_mousewheel(self, event: tk.Event) -> None:
        if self.active_tab != "colors" or not self.favorites:
            return
        widget = self.root.winfo_containing(event.x_root, event.y_root)
        if widget is None:
            return
        cur: Optional[tk.Misc] = widget
        in_colors = False
        while cur is not None:
            if cur == self.colors_canvas:
                in_colors = True
                break
            cur = cur.master
        if in_colors:
            delta = int(-1 * (event.delta / 120))
            if delta != 0:
                self.colors_canvas.yview_scroll(delta, "units")

    def _rebuild_colors_grid(self) -> None:
        for child in self.colors_inner.winfo_children():
            child.destroy()
        self._orb_tiles.clear()

        for idx, item in enumerate(PRESET_COLORS):
            r = idx // 5
            c = idx % 5
            tile = ColorOrbTile(
                self.colors_inner,
                item=item,
                selected=(item["hex"].upper() == self.active_hex.upper()),
                on_select=self._on_preset_selected,
                height=58,
            )
            tile.grid(row=r, column=c, padx=4, pady=3, sticky="nsew")
            self._orb_tiles.append(tile)

        if self.favorites:
            if not self.colors_scroll.winfo_ismapped():
                self.colors_scroll.pack(side="right", fill="y", padx=(4, 0))
            tk.Label(
                self.colors_inner,
                text="Kayıtlı Renklerim",
                bg=BG_APP,
                fg=TEXT_MUTED,
                font=(FONT_FAMILY, 8, "bold"),
                anchor="w",
            ).grid(row=4, column=0, columnspan=5, sticky="w", padx=6, pady=(7, 2))

            for f_idx, fav in enumerate(self.favorites):
                r = 5 + (f_idx // 5)
                c = f_idx % 5
                tile = ColorOrbTile(
                    self.colors_inner,
                    item=fav,
                    selected=(fav["hex"].upper() == self.active_hex.upper()),
                    on_select=self._on_preset_selected,
                    on_delete=self._on_delete_favorite,
                    height=58,
                )
                tile.grid(row=r, column=c, padx=4, pady=3, sticky="nsew")
                self._orb_tiles.append(tile)
        else:
            if self.colors_scroll.winfo_ismapped():
                self.colors_scroll.pack_forget()
            self.colors_canvas.yview_moveto(0.0)
            tk.Label(
                self.colors_inner,
                text="Özel Renk sekmesinden kaydettiğin renkler doğrudan burada görünür",
                bg=BG_APP,
                fg=TEXT_DIM,
                font=(FONT_FAMILY, 8),
                anchor="w",
            ).grid(row=4, column=0, columnspan=5, sticky="w", padx=6, pady=(6, 0))

    def _build_studio_tab(self, parent: tk.Widget) -> tk.Frame:
        frame = tk.Frame(parent, bg=BG_APP)

        panel = tk.Frame(
            frame,
            bg=BG_PANEL,
            highlightbackground=BORDER_HAIRLINE,
            highlightthickness=1,
        )
        panel.pack(fill="both", expand=True, padx=2, pady=2)

        inner = tk.Frame(panel, bg=BG_PANEL)
        inner.pack(fill="both", expand=True, padx=18, pady=12)
        inner.grid_columnconfigure(0, weight=0)
        inner.grid_columnconfigure(1, weight=1)
        inner.grid_rowconfigure(0, weight=1)

        # Left: 2D Spectrum Pad
        left = tk.Frame(inner, bg=BG_PANEL)
        left.grid(row=0, column=0, sticky="nw", padx=(0, 22))

        tk.Label(
            left,
            text="Renk Spektrumu",
            bg=BG_PANEL,
            fg=TEXT_PRIMARY,
            font=(FONT_FAMILY, 10, "bold"),
            anchor="w",
        ).pack(anchor="w", pady=(0, 8))

        self.spectrum_pad = ColorSpectrumPad(left, self.active_hex, self._on_spectrum_pick)
        self.spectrum_pad.pack(anchor="w")

        # Right: RGB Sliders + HEX + Save Custom Color
        right = tk.Frame(inner, bg=BG_PANEL)
        right.grid(row=0, column=1, sticky="nsew")

        tk.Label(
            right,
            text="Hassas Ayar & Renk Kaydet",
            bg=BG_PANEL,
            fg=TEXT_PRIMARY,
            font=(FONT_FAMILY, 10, "bold"),
            anchor="w",
        ).pack(anchor="w", pady=(0, 6))

        r, g, b = hex_to_rgb(self.active_hex)
        self.r_slider, self.r_val_lbl = self._build_rgb_row(right, "R", r, "#EF4444", "r")
        self.g_slider, self.g_val_lbl = self._build_rgb_row(right, "G", g, "#22C55E", "g")
        self.b_slider, self.b_val_lbl = self._build_rgb_row(right, "B", b, "#3B82F6", "b")

        hex_row = tk.Frame(right, bg=BG_PANEL)
        hex_row.pack(fill="x", pady=(8, 6))

        tk.Label(
            hex_row, text="HEX", bg=BG_PANEL, fg=TEXT_MUTED, font=(FONT_FAMILY, 8, "bold")
        ).pack(side="left", padx=(0, 8))

        self.hex_var = tk.StringVar(value=self.active_hex)
        self.hex_entry = tk.Entry(
            hex_row,
            textvariable=self.hex_var,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            font=("Consolas", 10, "bold"),
            width=10,
            highlightbackground=BORDER_STRONG,
            highlightthickness=1,
        )
        self.hex_entry.pack(side="left", ipady=4, padx=(0, 8))
        self.hex_entry.bind("<Return>", lambda _e: self._apply_hex_entry())

        self.apply_hex_btn = PillButton(
            hex_row,
            text="Uygula",
            command=self._apply_hex_entry,
            width=76,
            height=28,
            bg_parent=BG_PANEL,
        )
        self.apply_hex_btn.set_active(True, FALLBACK_ACCENT)
        self.apply_hex_btn.pack(side="left", padx=(0, 6))

        PillButton(
            hex_row,
            text="Sistem Seçicisi",
            command=self._open_color_picker,
            width=108,
            height=28,
            bg_parent=BG_PANEL,
        ).pack(side="left")

        fav_row = tk.Frame(right, bg=BG_PANEL)
        fav_row.pack(fill="x", pady=(2, 2))

        self.fav_name_var = tk.StringVar(value="")
        self.fav_entry = tk.Entry(
            fav_row,
            textvariable=self.fav_name_var,
            bg=BG_INPUT,
            fg=TEXT_PRIMARY,
            insertbackground=TEXT_PRIMARY,
            relief="flat",
            font=(FONT_FAMILY, 9),
            highlightbackground=BORDER_STRONG,
            highlightthickness=1,
        )
        self.fav_entry.pack(side="left", fill="x", expand=True, ipady=4, padx=(0, 8))
        self.fav_entry.bind("<Return>", lambda _e: self._add_favorite())

        self.save_color_btn = PillButton(
            fav_row,
            text="+ Rengi Kaydet",
            command=self._add_favorite,
            width=120,
            height=28,
            bg_parent=BG_PANEL,
        )
        self.save_color_btn.set_active(True, FALLBACK_ACCENT)
        self.save_color_btn.pack(side="right")

        self.feedback_lbl = tk.Label(
            right,
            text="Ad yazıp '+ Rengi Kaydet'e bas — Renkler sekmesine de eklenir",
            bg=BG_PANEL,
            fg=TEXT_DIM,
            font=(FONT_FAMILY, 8),
            anchor="w",
        )
        self.feedback_lbl.pack(anchor="w", pady=(2, 4))

        studio_fav_row = tk.Frame(right, bg=BG_PANEL)
        studio_fav_row.pack(fill="x", pady=(2, 0))

        tk.Label(
            studio_fav_row,
            text="Kayıtlı:",
            bg=BG_PANEL,
            fg=TEXT_MUTED,
            font=(FONT_FAMILY, 8, "bold"),
        ).pack(side="left", padx=(0, 6))

        self.studio_fav_wrap = tk.Frame(studio_fav_row, bg=BG_PANEL)
        self.studio_fav_wrap.pack(side="left", fill="x", expand=True)
        self._rebuild_studio_favorites()

        return frame

    def _rebuild_studio_favorites(self) -> None:
        for child in self.studio_fav_wrap.winfo_children():
            child.destroy()

        if not self.favorites:
            tk.Label(
                self.studio_fav_wrap,
                text="Henüz kayıtlı özel rengin yok",
                bg=BG_PANEL,
                fg=TEXT_DIM,
                font=(FONT_FAMILY, 8),
                anchor="w",
            ).pack(side="left")
            return

        for fav in self.favorites[:4]:
            chip = FavoriteChip(
                self.studio_fav_wrap,
                fav=fav,
                selected=(fav["hex"].upper() == self.active_hex.upper()),
                on_select=self._on_preset_selected,
                on_delete=self._on_delete_favorite,
                bg_parent=BG_PANEL,
                fill_normal=BG_SURFACE,
            )
            chip.pack(side="left", padx=(0, 5))

        if len(self.favorites) > 4:
            tk.Label(
                self.studio_fav_wrap,
                text=f"+{len(self.favorites) - 4}",
                bg=BG_PANEL,
                fg=TEXT_MUTED,
                font=(FONT_FAMILY, 8, "bold"),
            ).pack(side="left", padx=(2, 0))

    def _build_rgb_row(
        self,
        parent: tk.Widget,
        label: str,
        initial: int,
        color: str,
        channel: str,
    ) -> Tuple[ModernSlider, tk.Label]:
        row = tk.Frame(parent, bg=BG_PANEL)
        row.pack(fill="x", pady=2)

        tk.Label(
            row, text=label, bg=BG_PANEL, fg=color, font=("Consolas", 9, "bold"), width=2, anchor="w"
        ).pack(side="left")

        slider = ModernSlider(
            row,
            min_val=0,
            max_val=255,
            initial=initial,
            fill_color=color,
            height=22,
            bg_color=BG_PANEL,
            on_change=lambda v, fin, ch=channel: self._on_rgb_slider(ch, v, fin),
        )
        slider.pack(side="left", fill="x", expand=True, padx=(6, 8))

        lbl = tk.Label(
            row, text=str(initial), bg=BG_PANEL, fg=TEXT_PRIMARY, font=("Consolas", 9), width=3, anchor="e"
        )
        lbl.pack(side="right")
        return slider, lbl

    def _build_effects_tab(self, parent: tk.Widget) -> tk.Frame:
        frame = tk.Frame(parent, bg=BG_APP)

        grid_wrap = tk.Frame(frame, bg=BG_APP)
        grid_wrap.pack(fill="x")
        for c in range(4):
            grid_wrap.grid_columnconfigure(c, weight=1, uniform="col_eff")

        self._effect_cards.clear()
        for idx, (mkey, title, subtitle, stops) in enumerate(MODE_INFO):
            r = idx // 4
            c = idx % 4
            cspan = 2 if mkey == "custom" else 1
            card_stops = self.custom_effect_colors if mkey == "custom" else stops
            card = EffectCard(
                grid_wrap,
                mode_key=mkey,
                title=title,
                subtitle=subtitle,
                stops=card_stops,
                selected=(mkey == self.mode),
                on_select=self._set_mode,
                height=62,
            )
            card.grid(row=r, column=c, columnspan=cspan, padx=4, pady=3, sticky="nsew")
            self._effect_cards[mkey] = card

        # Panel 1: Standard Effects Bar (for modes 1..6)
        self.std_effect_bar = tk.Frame(
            frame,
            bg=BG_PANEL,
            highlightbackground=BORDER_HAIRLINE,
            highlightthickness=1,
        )
        std_in = tk.Frame(self.std_effect_bar, bg=BG_PANEL)
        std_in.pack(fill="x", padx=14, pady=10)

        row_top = tk.Frame(std_in, bg=BG_PANEL)
        row_top.pack(fill="x")

        tk.Label(
            row_top, text="Hız", bg=BG_PANEL, fg=TEXT_MUTED, font=(FONT_FAMILY, 9, "bold")
        ).pack(side="left", padx=(0, 8))

        self.speed_slider = ModernSlider(
            row_top,
            min_val=1,
            max_val=10,
            initial=self.speed,
            fill_color=FALLBACK_ACCENT,
            height=22,
            bg_color=BG_PANEL,
            on_change=self._on_speed_slider,
        )
        self.speed_slider.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.speed_val_lbl = tk.Label(
            row_top,
            text=str(self.speed),
            bg=BG_PANEL,
            fg=TEXT_PRIMARY,
            font=("Consolas", 10, "bold"),
            width=2,
        )
        self.speed_val_lbl.pack(side="left", padx=(0, 18))

        tk.Label(
            row_top,
            text="2. Renk:",
            bg=BG_PANEL,
            fg=TEXT_MUTED,
            font=(FONT_FAMILY, 8, "bold"),
        ).pack(side="left", padx=(0, 8))

        self.sec_color_pill = PillButton(
            row_top,
            text=self.secondary_hex,
            command=self._pick_secondary_color,
            width=155,
            height=28,
            bg_parent=BG_PANEL,
            swatch_hex=self.secondary_hex,
        )
        self.sec_color_pill.pack(side="right")

        tk.Label(
            std_in,
            text="İpucu: Kendi seçtiğin renklerle animasyon yapmak için '★ Özel Efekt' kartını seç.",
            bg=BG_PANEL,
            fg=TEXT_DIM,
            font=(FONT_FAMILY, 8),
            anchor="w",
        ).pack(anchor="w", pady=(6, 0))

        # Panel 2: 7th Effect Custom Builder (for mode == "custom")
        self.custom_effect_panel = tk.Frame(
            frame,
            bg=BG_PANEL,
            highlightbackground=BORDER_HAIRLINE,
            highlightthickness=1,
        )
        cust_in = tk.Frame(self.custom_effect_panel, bg=BG_PANEL)
        cust_in.pack(fill="both", expand=True, padx=12, pady=8)

        # Row 1: Base style picker + Speed slider
        r1 = tk.Frame(cust_in, bg=BG_PANEL)
        r1.pack(fill="x", pady=(0, 6))

        tk.Label(
            r1, text="Temel Stil:", bg=BG_PANEL, fg=TEXT_MUTED, font=(FONT_FAMILY, 8, "bold")
        ).pack(side="left", padx=(0, 6))

        self._base_style_pills.clear()
        for skey, slabel, sw in BASE_STYLE_OPTIONS:
            pill = PillButton(
                r1,
                text=slabel,
                command=lambda s=skey: self._set_custom_effect_base(s),
                width=sw,
                height=24,
                bg_parent=BG_PANEL,
                fill_normal=BG_SURFACE,
                radius=7,
            )
            pill.pack(side="left", padx=(0, 3))
            self._base_style_pills[skey] = pill

        tk.Label(
            r1, text="Hız", bg=BG_PANEL, fg=TEXT_MUTED, font=(FONT_FAMILY, 8, "bold")
        ).pack(side="left", padx=(8, 4))

        self.custom_speed_slider = ModernSlider(
            r1,
            min_val=1,
            max_val=10,
            initial=self.speed,
            fill_color=FALLBACK_ACCENT,
            height=20,
            bg_color=BG_PANEL,
            on_change=self._on_speed_slider,
        )
        self.custom_speed_slider.pack(side="left", fill="x", expand=True, padx=(0, 4))

        self.custom_speed_val_lbl = tk.Label(
            r1,
            text=str(self.speed),
            bg=BG_PANEL,
            fg=TEXT_PRIMARY,
            font=("Consolas", 9, "bold"),
            width=2,
        )
        self.custom_speed_val_lbl.pack(side="right")

        # Row 2: Custom Color Sequence Strip
        r2 = tk.Frame(cust_in, bg=BG_PANEL)
        r2.pack(fill="x", pady=(0, 6))

        tk.Label(
            r2, text="Renklerin:", bg=BG_PANEL, fg=TEXT_MUTED, font=(FONT_FAMILY, 8, "bold")
        ).pack(side="left", anchor="n", pady=(3, 0), padx=(0, 8))

        self.custom_colors_wrap = tk.Frame(r2, bg=BG_PANEL)
        self.custom_colors_wrap.pack(side="left", fill="x", expand=True)

        # Row 3: Action buttons + count
        r3 = tk.Frame(cust_in, bg=BG_PANEL)
        r3.pack(fill="x")

        self.pick_list_btn = PillButton(
            r3,
            text="+ Listeden Ekle",
            command=self._open_custom_color_menu,
            width=114,
            height=26,
            bg_parent=BG_PANEL,
        )
        self.pick_list_btn.pack(side="left", padx=(0, 6))

        PillButton(
            r3,
            text="+ Renk Seç",
            command=self._pick_custom_color_dialog,
            width=92,
            height=26,
            bg_parent=BG_PANEL,
        ).pack(side="left", padx=(0, 6))

        PillButton(
            r3,
            text="+ Aktif Renk",
            command=lambda: self._add_custom_effect_color(self.active_hex),
            width=94,
            height=26,
            bg_parent=BG_PANEL,
        ).pack(side="left", padx=(0, 6))

        PillButton(
            r3,
            text="Sıfırla",
            command=self._reset_custom_effect_colors,
            width=64,
            height=26,
            bg_parent=BG_PANEL,
        ).pack(side="left")

        self.custom_count_lbl = tk.Label(
            r3,
            text=f"{len(self.custom_effect_colors)}/{MAX_CUSTOM_EFFECT_COLORS} renk",
            bg=BG_PANEL,
            fg=TEXT_MUTED,
            font=("Consolas", 8),
        )
        self.custom_count_lbl.pack(side="right")

        self._rebuild_custom_effect_colors()
        self._update_effects_subpanel()

        return frame

    def _update_effects_subpanel(self) -> None:
        if self.mode == "custom":
            self.std_effect_bar.pack_forget()
            self.custom_effect_panel.pack(fill="x", padx=4, pady=(6, 0))
        else:
            self.custom_effect_panel.pack_forget()
            self.std_effect_bar.pack(fill="x", padx=4, pady=(8, 0))

    def _rebuild_custom_effect_colors(self) -> None:
        for child in self.custom_colors_wrap.winfo_children():
            child.destroy()

        for idx, hex_col in enumerate(self.custom_effect_colors):
            r_idx = idx // 6
            c_idx = idx % 6
            chip = FavoriteChip(
                self.custom_colors_wrap,
                fav={"name": hex_col.upper(), "hex": hex_col.upper()},
                selected=False,
                on_select=lambda item: self._preview_custom_chip(item["hex"]),
                on_delete=lambda _item, i=idx: self._remove_custom_effect_color(i),
                bg_parent=BG_PANEL,
                fill_normal=BG_SURFACE,
            )
            chip.grid(row=r_idx, column=c_idx, padx=(0, 4), pady=(0, 3), sticky="w")

        self.custom_count_lbl.configure(
            text=f"{len(self.custom_effect_colors)}/{MAX_CUSTOM_EFFECT_COLORS} renk"
        )

    def _build_bottom_dock(self, parent: tk.Widget) -> None:
        dock = tk.Frame(
            parent,
            bg=BG_PANEL,
            highlightbackground=BORDER_HAIRLINE,
            highlightthickness=1,
        )
        dock.pack(fill="x", pady=(10, 0))

        inner = tk.Frame(dock, bg=BG_PANEL)
        inner.pack(fill="x", padx=16, pady=9)

        tk.Label(
            inner, text="Parlaklık", bg=BG_PANEL, fg=TEXT_PRIMARY, font=(FONT_FAMILY, 9, "bold")
        ).pack(side="left", padx=(0, 10))

        self.bright_slider = ModernSlider(
            inner,
            min_val=0,
            max_val=100,
            initial=self.brightness_pct,
            fill_color=FALLBACK_ACCENT,
            height=24,
            bg_color=BG_PANEL,
            on_change=self._on_brightness_slider,
        )
        self.bright_slider.pack(side="left", fill="x", expand=True, padx=(0, 10))

        self.bright_val_lbl = tk.Label(
            inner,
            text=f"%{self.brightness_pct}",
            bg=BG_PANEL,
            fg=TEXT_PRIMARY,
            font=("Consolas", 10, "bold"),
            width=4,
            anchor="e",
        )
        self.bright_val_lbl.pack(side="left", padx=(0, 12))

        self._bright_pills.clear()
        for pct in (25, 50, 75, 100):
            pill = PillButton(
                inner,
                text=f"%{pct}",
                command=lambda p=pct: self._set_brightness(p, final=True),
                width=46,
                height=26,
                bg_parent=BG_PANEL,
                radius=8,
            )
            pill.pack(side="left", padx=2)
            self._bright_pills[pct] = pill

        badge_text, badge_col = self._hardware_status_info()
        tk.Label(
            inner,
            text=badge_text,
            bg=BG_SURFACE,
            fg=badge_col,
            font=(FONT_FAMILY, 8, "bold"),
            padx=10,
            pady=4,
        ).pack(side="right", padx=(10, 0))

    def _hardware_status_info(self) -> Tuple[str, str]:
        if self.controller.dry_run:
            return ("● Önizleme Modu", STATUS_WARN)
        if self.controller.connected:
            return ("● Donanım Bağlı • 0xBF", STATUS_OK)
        return ("● Sürücü Yok", STATUS_ERR)

    def _mode_display_name(self, mode_key: str) -> str:
        for key, title, _sub, _stops in MODE_INFO:
            if key == mode_key:
                return title
        return "Sabit Renk"

    def _show_tab(self, tab_key: str) -> None:
        self.active_tab = tab_key
        for key, frame in self._tab_frames.items():
            if key == tab_key:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()

    def _switch_tab(self, tab_key: str) -> None:
        self._show_tab(tab_key)
        self.seg_control.set_active(tab_key, safe_accent(self.active_hex))

    # ------------------------------------------------------------------
    # State Sync & Hardware Control
    # ------------------------------------------------------------------

    def _sync_ui_from_state(self, sync_spectrum: bool = True) -> None:
        accent = safe_accent(self.active_hex)
        r, g, b = hex_to_rgb(self.active_hex)

        self.r_slider.set(r)
        self.g_slider.set(g)
        self.b_slider.set(b)
        self.r_val_lbl.configure(text=str(r))
        self.g_val_lbl.configure(text=str(g))
        self.b_val_lbl.configure(text=str(b))
        self.hex_var.set(self.active_hex.upper())

        if sync_spectrum:
            self.spectrum_pad.set_hex(self.active_hex)

        name = find_preset_name(self.active_hex, self.favorites) or "Özel Renk"
        hero_hex = (
            self.custom_effect_colors[0]
            if (self.mode == "custom" and self.custom_effect_base == "static" and self.custom_effect_colors)
            else self.active_hex
        )
        hero_name = find_preset_name(hero_hex, self.favorites) or name
        self.hero.update_visuals(
            hero_hex,
            self.brightness_pct,
            self.power_on,
            display_name=hero_name,
            mode_label=self._mode_display_name(self.mode),
        )

        self.power_toggle.set_state(self.power_on, accent)
        self.seg_control.set_active(self.active_tab, accent)
        self.apply_hex_btn.set_active(True, accent)
        self.save_color_btn.set_active(True, accent)

        self.bright_slider.set(self.brightness_pct)
        self.bright_slider.set_fill_color(accent)
        self.bright_val_lbl.configure(text=f"%{self.brightness_pct}")
        for pct, pill in self._bright_pills.items():
            pill.set_active(pct == self.brightness_pct, accent)

        for tile in self._orb_tiles:
            tile.set_selected(tile.item["hex"].upper() == self.active_hex.upper())

        self._rebuild_studio_favorites()

        for mkey, card in self._effect_cards.items():
            if mkey == "custom":
                card.set_stops(self.custom_effect_colors)
            card.set_selected(mkey == self.mode, accent)

        for skey, pill in self._base_style_pills.items():
            pill.set_active(skey == self.custom_effect_base, accent)

        self.speed_slider.set(self.speed)
        self.speed_slider.set_fill_color(accent)
        self.speed_val_lbl.configure(text=str(self.speed))

        self.custom_speed_slider.set(self.speed)
        self.custom_speed_slider.set_fill_color(accent)
        self.custom_speed_val_lbl.configure(text=str(self.speed))

        self._update_effects_subpanel()

        sec_name = find_preset_name(self.secondary_hex, self.favorites)
        sec_text = f"{sec_name} ({self.secondary_hex})" if sec_name else self.secondary_hex
        if len(sec_text) > 19:
            sec_text = f"{sec_name[:10]}… {self.secondary_hex}" if sec_name else self.secondary_hex
        self.sec_color_pill.set_text_and_swatch(sec_text, self.secondary_hex)

    def _apply_initial_hardware_state(self) -> None:
        init_hex = (
            self.custom_effect_colors[0]
            if (self.mode == "custom" and self.custom_effect_base == "static" and self.custom_effect_colors)
            else self.active_hex
        )
        rgb = hex_to_rgb(init_hex)
        self.controller.set_power(self.power_on, self.brightness_pct, rgb)

    def _save_config(self) -> None:
        self.config_mgr.save(
            {
                "color": self.active_hex,
                "secondary_color": self.secondary_hex,
                "brightness": self.brightness_pct,
                "power": self.power_on,
                "mode": self.mode,
                "speed": self.speed,
                "favorites": self.favorites,
                "custom_effect_base": self.custom_effect_base,
                "custom_effect_colors": self.custom_effect_colors,
            }
        )

    def _apply_color_now(
        self,
        hex_color: str,
        final: bool = True,
        wake_power: bool = True,
        sync_spectrum: bool = True,
    ) -> None:
        norm = normalize_hex(hex_color)
        if not norm:
            return
        self.active_hex = norm

        if wake_power and not self.power_on:
            self.power_on = True
            self.controller.set_brightness_percent(self.brightness_pct, force=True)

        if self.power_on and self.mode == "static":
            r, g, b = hex_to_rgb(self.active_hex)
            self.controller.set_color(r, g, b, force=final)

        self._sync_ui_from_state(sync_spectrum=sync_spectrum)
        if final:
            self._save_config()

    # ------------------------------------------------------------------
    # Event Handlers
    # ------------------------------------------------------------------

    def _on_preset_selected(self, item: Dict[str, str]) -> None:
        if self.mode in ("rainbow", "supernova", "nebula", "custom"):
            self.mode = "static"
        self._apply_color_now(item["hex"], final=True, wake_power=True, sync_spectrum=True)
        self._update_animation_loop()

    def _on_spectrum_pick(self, hex_color: str, final: bool) -> None:
        if self.mode in ("rainbow", "supernova", "nebula", "custom"):
            self.mode = "static"
        self._apply_color_now(hex_color, final=final, wake_power=True, sync_spectrum=False)
        if final:
            self._update_animation_loop()

    def _on_rgb_slider(self, channel: str, value: int, final: bool) -> None:
        r, g, b = hex_to_rgb(self.active_hex)
        if channel == "r":
            r = value
        elif channel == "g":
            g = value
        elif channel == "b":
            b = value
        if self.mode in ("rainbow", "supernova", "nebula", "custom"):
            self.mode = "static"
        self._apply_color_now(rgb_to_hex(r, g, b), final=final, wake_power=True, sync_spectrum=True)
        if final:
            self._update_animation_loop()

    def _apply_hex_entry(self) -> None:
        norm = normalize_hex(self.hex_var.get())
        if not norm:
            self._set_feedback("Geçersiz HEX kodu! Örnek: #4169E1", STATUS_ERR)
            return
        if self.mode in ("rainbow", "supernova", "nebula", "custom"):
            self.mode = "static"
        self._apply_color_now(norm, final=True, wake_power=True, sync_spectrum=True)
        self._update_animation_loop()
        self._set_feedback(f"{norm} klavyeye uygulandı.", STATUS_OK)

    def _open_color_picker(self) -> None:
        picked = colorchooser.askcolor(
            color=self.active_hex, title="Klavye Rengi Seç", parent=self.root
        )
        if picked and picked[1]:
            if self.mode in ("rainbow", "supernova", "nebula", "custom"):
                self.mode = "static"
            self._apply_color_now(picked[1], final=True, wake_power=True, sync_spectrum=True)
            self._update_animation_loop()

    def _add_favorite(self) -> None:
        raw_name = self.fav_name_var.get().strip()
        name = raw_name[:32] if raw_name else f"Favori {self.active_hex.upper()}"
        hex_code = self.active_hex.upper()

        for existing in self.favorites:
            if existing["hex"].upper() == hex_code and existing["name"].lower() == name.lower():
                self._set_feedback("Bu renk aynı isimle zaten favorilerde.", STATUS_WARN)
                return

        self.favorites.append({"name": name, "hex": hex_code})
        self.fav_name_var.set("")
        self._save_config()
        self._rebuild_colors_grid()
        self._sync_ui_from_state(sync_spectrum=False)
        self._set_feedback(f"'{name}' kaydedildi ve Renkler sekmesine eklendi!", STATUS_OK)

    def _on_delete_favorite(self, fav: Dict[str, str]) -> None:
        target_hex = fav["hex"].upper()
        target_name = fav["name"]
        self.favorites = [
            f
            for f in self.favorites
            if not (f["hex"].upper() == target_hex and f["name"] == target_name)
        ]
        self._save_config()
        self._rebuild_colors_grid()
        self._sync_ui_from_state(sync_spectrum=False)

    def _set_feedback(self, msg: str, color: str) -> None:
        self.feedback_lbl.configure(text=msg, fg=color)

    def _on_brightness_slider(self, value: int, final: bool) -> None:
        self._set_brightness(value, final=final)

    def _current_static_hex(self) -> str:
        if self.mode == "custom" and self.custom_effect_base == "static" and self.custom_effect_colors:
            return self.custom_effect_colors[0]
        return self.active_hex

    def _set_brightness(self, percent: int, final: bool = True) -> None:
        pct = max(0, min(100, int(percent)))
        self.brightness_pct = pct
        if pct > 0 and not self.power_on:
            self.power_on = True
            r, g, b = hex_to_rgb(self._current_static_hex())
            self.controller.set_color(r, g, b, force=True)

        if self.power_on:
            self.controller.set_brightness_percent(pct, force=final)

        self._sync_ui_from_state(sync_spectrum=False)
        if final:
            self._save_config()
            self._update_animation_loop()

    def _toggle_power(self) -> None:
        self.power_on = not self.power_on
        if self.power_on and self.brightness_pct == 0:
            self.brightness_pct = 50
        rgb = hex_to_rgb(self._current_static_hex())
        self.controller.set_power(self.power_on, self.brightness_pct, rgb)
        self._sync_ui_from_state(sync_spectrum=False)
        self._save_config()
        self._update_animation_loop()

    def _set_mode(self, mode: str) -> None:
        if mode not in VALID_MODES:
            return
        self.mode = mode
        if not self.power_on:
            self.power_on = True
            self.controller.set_brightness_percent(self.brightness_pct, force=True)
        if mode == "static":
            r, g, b = hex_to_rgb(self.active_hex)
            self.controller.set_color(r, g, b, force=True)
            self.controller.set_brightness_percent(self.brightness_pct, force=True)
        elif mode == "custom" and self.custom_effect_base == "static":
            target = self.custom_effect_colors[0] if self.custom_effect_colors else self.active_hex
            r, g, b = hex_to_rgb(target)
            self.controller.set_color(r, g, b, force=True)
            self.controller.set_brightness_percent(self.brightness_pct, force=True)
        self._sync_ui_from_state(sync_spectrum=False)
        self._save_config()
        self._update_animation_loop()

    def _set_custom_effect_base(self, base_style: str) -> None:
        if base_style not in BASE_EFFECT_STYLES:
            return
        self.custom_effect_base = base_style
        if self.mode != "custom":
            self.mode = "custom"
        if not self.power_on:
            self.power_on = True
            self.controller.set_brightness_percent(self.brightness_pct, force=True)
        if base_style == "static":
            target = self.custom_effect_colors[0] if self.custom_effect_colors else self.active_hex
            r, g, b = hex_to_rgb(target)
            self.controller.set_color(r, g, b, force=True)
            self.controller.set_brightness_percent(self.brightness_pct, force=True)
        self._sync_ui_from_state(sync_spectrum=False)
        self._save_config()
        self._update_animation_loop()

    def _add_custom_effect_color(self, hex_color: str) -> None:
        norm = normalize_hex(hex_color)
        if not norm:
            return
        if len(self.custom_effect_colors) >= MAX_CUSTOM_EFFECT_COLORS:
            return
        self.custom_effect_colors.append(norm)
        self.custom_effect_colors = sanitize_custom_colors(self.custom_effect_colors)
        self._rebuild_custom_effect_colors()
        if self.mode == "custom" and self.custom_effect_base == "static" and self.power_on:
            r, g, b = hex_to_rgb(self.custom_effect_colors[0])
            self.controller.set_color(r, g, b, force=True)
        self._sync_ui_from_state(sync_spectrum=False)
        self._save_config()

    def _remove_custom_effect_color(self, index: int) -> None:
        if len(self.custom_effect_colors) <= 1:
            return
        if 0 <= index < len(self.custom_effect_colors):
            self.custom_effect_colors.pop(index)
            self._rebuild_custom_effect_colors()
            if self.mode == "custom" and self.custom_effect_base == "static" and self.power_on:
                r, g, b = hex_to_rgb(self.custom_effect_colors[0])
                self.controller.set_color(r, g, b, force=True)
            self._sync_ui_from_state(sync_spectrum=False)
            self._save_config()

    def _reset_custom_effect_colors(self) -> None:
        self.custom_effect_colors = [self.active_hex.upper()]
        self._rebuild_custom_effect_colors()
        if self.mode == "custom" and self.custom_effect_base == "static" and self.power_on:
            r, g, b = hex_to_rgb(self.custom_effect_colors[0])
            self.controller.set_color(r, g, b, force=True)
        self._sync_ui_from_state(sync_spectrum=False)
        self._save_config()

    def _preview_custom_chip(self, hex_color: str) -> None:
        if self.mode == "custom" and self.custom_effect_base == "static" and self.power_on:
            r, g, b = hex_to_rgb(hex_color)
            self.controller.set_color(r, g, b, force=True)
            self.hero.update_visuals(hex_color, self.brightness_pct, True)

    def _pick_custom_color_dialog(self) -> None:
        picked = colorchooser.askcolor(
            color=self.active_hex,
            title="Özel Efekt — Renk Ekle",
            parent=self.root,
        )
        if picked and picked[1]:
            self._add_custom_effect_color(picked[1])

    def _open_custom_color_menu(self) -> None:
        menu = tk.Menu(
            self.root,
            tearoff=0,
            bg=BG_PANEL,
            fg=TEXT_PRIMARY,
            activebackground=BG_HOVER,
            activeforeground=TEXT_PRIMARY,
            bd=0,
        )
        if self.favorites:
            menu.add_command(label="— Kayıtlı Renklerim —", state="disabled")
            for fav in self.favorites:
                fhex = fav["hex"].upper()
                menu.add_command(
                    label=f"●  {fav['name']} ({fhex})",
                    command=lambda hx=fhex: self._add_custom_effect_color(hx),
                )
            menu.add_separator()
        for item in PRESET_COLORS:
            phex = item["hex"].upper()
            menu.add_command(
                label=f"●  {item['name']} ({phex})",
                command=lambda hx=phex: self._add_custom_effect_color(hx),
            )
        bx = self.pick_list_btn.winfo_rootx()
        by = self.pick_list_btn.winfo_rooty() + self.pick_list_btn.winfo_height()
        try:
            menu.tk_popup(bx, by)
        finally:
            menu.grab_release()

    def _on_speed_slider(self, value: int, final: bool) -> None:
        self.speed = max(1, min(10, int(value)))
        self.speed_val_lbl.configure(text=str(self.speed))
        self.custom_speed_val_lbl.configure(text=str(self.speed))
        self.speed_slider.set(self.speed)
        self.custom_speed_slider.set(self.speed)
        if final:
            self._save_config()

    def _pick_secondary_color(self) -> None:
        picked = colorchooser.askcolor(
            color=self.secondary_hex,
            title="İki Renk Geçişi — 2. Renk Seç",
            parent=self.root,
        )
        if picked and picked[1]:
            norm = normalize_hex(picked[1])
            if norm:
                self.secondary_hex = norm
                self._sync_ui_from_state(sync_spectrum=False)
                self._save_config()

    # ------------------------------------------------------------------
    # Animation Engine (~15 Hz, active only when mode != static & power_on)
    # ------------------------------------------------------------------

    def _update_animation_loop(self) -> None:
        if self._anim_after_id is not None:
            self.root.after_cancel(self._anim_after_id)
            self._anim_after_id = None

        is_static = self.mode == "static" or (
            self.mode == "custom" and self.custom_effect_base == "static"
        )
        if self.power_on and not is_static:
            self._anim_after_id = self.root.after(ANIM_INTERVAL_MS, self._anim_tick)

    def _anim_tick(self) -> None:
        self._anim_after_id = None
        if not self.power_on or self.mode == "static":
            return
        if self.mode == "custom" and self.custom_effect_base == "static":
            return

        step = 0.022 + (self.speed * 0.017)
        self._anim_phase = (self._anim_phase + step) % (2.0 * math.pi * 100.0)
        t_cycle = (self._anim_phase / (2.0 * math.pi)) % 1.0

        if self.mode == "breathe":
            r, g, b = hex_to_rgb(self.active_hex)
            factor = 0.14 + 0.86 * (0.5 - 0.5 * math.cos(self._anim_phase))
            ar, ag, ab = round(r * factor), round(g * factor), round(b * factor)
        elif self.mode == "dual":
            r1, g1, b1 = hex_to_rgb(self.active_hex)
            r2, g2, b2 = hex_to_rgb(self.secondary_hex)
            t = 0.5 - 0.5 * math.cos(self._anim_phase)
            ar = round(r1 + (r2 - r1) * t)
            ag = round(g1 + (g2 - g1) * t)
            ab = round(b1 + (b2 - b1) * t)
        elif self.mode == "supernova":
            ar, ag, ab = interpolate_stops(SUPERNOVA_STOPS, t_cycle)
        elif self.mode == "nebula":
            ar, ag, ab = interpolate_stops(NEBULA_STOPS, t_cycle)
        elif self.mode == "rainbow":
            rf, gf, bf = colorsys.hsv_to_rgb(t_cycle, 1.0, 1.0)
            ar, ag, ab = round(rf * 255), round(gf * 255), round(bf * 255)
        elif self.mode == "custom":
            ar, ag, ab = evaluate_custom_effect(
                self.custom_effect_base, self.custom_effect_colors, self._anim_phase
            )
        else:
            return

        self.controller.set_color(ar, ag, ab, force=False)
        self.hero.update_visuals(rgb_to_hex(ar, ag, ab), self.brightness_pct, True)
        self._anim_after_id = self.root.after(ANIM_INTERVAL_MS, self._anim_tick)

    def _on_close(self) -> None:
        self._exit_completely()


def apply_last_and_exit(dry_run: bool = False) -> int:
    """Headless mode: apply saved color and brightness from config.json and exit."""
    cfg = ConfigManager().load()
    controller = ClevoRGBController(dry_run=dry_run)
    if not dry_run and not controller.connected:
        print(controller.last_error or "Donanım bağlantısı kurulamadı.")
        return 1
    rgb = hex_to_rgb(cfg["color"])
    ok = controller.set_power(bool(cfg["power"]), int(cfg["brightness"]), rgb)
    return 0 if ok else 1


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="RGB Studio — Clevo DCHU Klavye Kontrolü")
    parser.add_argument("--apply-last", action="store_true", help="Kayıtlı rengi uygula ve çık")
    parser.add_argument("--dry-run", action="store_true", help="Donanıma yazmadan test modunda aç")
    args = parser.parse_args(argv)

    if args.apply_last:
        return apply_last_and_exit(dry_run=args.dry_run)

    guard: Optional[SingleInstanceGuard] = None
    if not args.dry_run and sys.platform == "win32":
        guard = SingleInstanceGuard()
        if not guard.acquire():
            notify_existing_instance(window_title=f"{detect_system_model()} — RGB Studio")
            return 0

    try:
        enable_windows_dpi_awareness()
        root = tk.Tk()
        controller = ClevoRGBController(dry_run=args.dry_run)
        config_mgr = ConfigManager()
        MonsterRGBApp(root, controller, config_mgr)
        root.mainloop()
    finally:
        if guard is not None:
            guard.release()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
