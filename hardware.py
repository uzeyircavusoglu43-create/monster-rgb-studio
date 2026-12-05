"""Low-level hardware controller for Clevo DCHU single-zone RGB keyboards."""

from __future__ import annotations

import ctypes
import glob
import os
import sys
import threading
import time
from typing import Optional, Tuple

FACTORY_MAX_BRIGHTNESS = 0xBF  # 191 - verified factory maximum in LedKeyboardSetting.exe
CMD_KB_LED = 0x67              # 103 - Clevo DCHU single-zone keyboard LED command
SUBCMD_COLOR = 0xF0            # [G, R, B, 0xF0]
SUBCMD_BRIGHTNESS = 0xF4       # [level, 0x00, 0x00, 0xF4]

_OEM_PLACEHOLDERS = {
    "",
    "to be filled by o.e.m.",
    "default string",
    "system product name",
    "system manufacturer",
    "not applicable",
    "not specified",
    "n/a",
    "none",
    "o.e.m.",
}


def format_system_model(manufacturer: str, product: str, baseboard: str = "") -> str:
    """Format BIOS manufacturer/product names into a clean display label."""
    def _clean(val: str) -> str:
        text = str(val or "").strip()
        return "" if text.lower() in _OEM_PLACEHOLDERS else text

    mfg = _clean(manufacturer)
    model = _clean(product) or _clean(baseboard)

    if mfg and model:
        combined = model if model.lower().startswith(mfg.lower()) else f"{mfg} {model}"
    elif model or mfg:
        combined = model or mfg
    else:
        combined = "Clevo RGB PC"

    return combined if len(combined) <= 36 else combined[:35] + "…"


def detect_system_model() -> str:
    """Detect host PC manufacturer and model via Windows BIOS registry (zero admin/WMI overhead)."""
    if sys.platform != "win32":
        return "Clevo RGB PC"
    try:
        import winreg

        vals = {"SystemManufacturer": "", "SystemProductName": "", "BaseBoardProduct": ""}
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS") as key:
            for name in vals:
                try:
                    raw, _ = winreg.QueryValueEx(key, name)
                    vals[name] = str(raw or "")
                except OSError:
                    pass
        return format_system_model(
            vals["SystemManufacturer"],
            vals["SystemProductName"],
            vals["BaseBoardProduct"],
        )
    except Exception:
        return "Clevo RGB PC"


def clamp_byte(value: int | float) -> int:
    """Clamp an integer/float value to 0..255."""
    return max(0, min(255, int(round(value))))


def clamp_brightness_percent(percent: int | float) -> int:
    """Clamp brightness percentage to 0..100."""
    return max(0, min(100, int(round(percent))))


def brightness_percent_to_hw(percent: int | float) -> int:
    """Map 0..100% brightness linearly to factory-safe 0..191 (0x00..0xBF)."""
    pct = clamp_brightness_percent(percent)
    return max(0, min(FACTORY_MAX_BRIGHTNESS, round(pct / 100.0 * FACTORY_MAX_BRIGHTNESS)))


def build_color_payload(r: int, g: int, b: int) -> list[int]:
    """Build the 4-byte Clevo GRB payload [G, R, B, 0xF0] for SetDCHU_Data(0x67, ...)."""
    return [clamp_byte(g), clamp_byte(r), clamp_byte(b), SUBCMD_COLOR]


def build_brightness_payload(percent: int | float) -> list[int]:
    """Build the 4-byte Clevo brightness payload [hw_level, 0, 0, 0xF4]."""
    return [brightness_percent_to_hw(percent), 0x00, 0x00, SUBCMD_BRIGHTNESS]


def find_dchu_dll() -> Optional[str]:
    """Locate 64-bit InsydeDCHU.dll on this machine in priority order."""
    candidates: list[str] = [
        r"C:\Program Files (x86)\ControlCenter\DCHU\InsydeDCHU.dll",
        r"C:\Program Files (x86)\ControlCenter\InsydeDCHU.dll",
    ]

    try:
        winapps_matches = sorted(
            glob.glob(r"C:\Program Files\WindowsApps\CLEVOCO.LedKeyboardSetting_*\CC\InsydeDCHU.dll"),
            reverse=True,
        )
        candidates.extend(winapps_matches)
    except OSError:
        pass

    local_dir = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(local_dir, "InsydeDCHU.dll"))

    for path in candidates:
        try:
            if path and os.path.isfile(path):
                return path
        except OSError:
            continue
    return None


class ClevoRGBController:
    """Thread-safe controller for Clevo single-zone RGB keyboard via InsydeDCHU.dll."""

    def __init__(
        self,
        dll_path: Optional[str] = None,
        dry_run: bool = False,
        min_interval: float = 0.035,
    ) -> None:
        self.dry_run = dry_run
        self.min_interval = max(0.0, float(min_interval))
        self.dll_path: Optional[str] = dll_path
        self.connected: bool = False
        self.last_error: Optional[str] = None
        self.last_return_code: Optional[int] = None
        self.last_payloads: list[Tuple[int, list[int]]] = []

        self._lock = threading.Lock()
        self._dll = None
        self._dll_dir_handle = None
        self._last_color_ts: float = 0.0
        self._last_brightness_ts: float = 0.0

        if not self.dry_run:
            self._load_dll()

    def _load_dll(self) -> None:
        """Load InsydeDCHU.dll and configure SetDCHU_Data ctypes signature."""
        path = self.dll_path or find_dchu_dll()
        if not path or not os.path.isfile(path):
            self.connected = False
            self.last_error = "InsydeDCHU.dll bulunamadı. Monster Kontrol Merkezi kurulu olmalı."
            return

        self.dll_path = path
        dll_dir = os.path.dirname(os.path.abspath(path))
        try:
            if hasattr(os, "add_dll_directory"):
                self._dll_dir_handle = os.add_dll_directory(dll_dir)
            dll = ctypes.CDLL(path)
            dll.SetDCHU_Data.argtypes = [
                ctypes.c_int,
                ctypes.POINTER(ctypes.c_ubyte),
                ctypes.c_int,
            ]
            dll.SetDCHU_Data.restype = ctypes.c_int
            self._dll = dll
            self.connected = True
            self.last_error = None
        except OSError as exc:
            self._dll = None
            self.connected = False
            self.last_error = f"InsydeDCHU.dll yüklenemedi: {exc}"
        except AttributeError as exc:
            self._dll = None
            self.connected = False
            self.last_error = f"SetDCHU_Data fonksiyonu bulunamadı: {exc}"

    def _send_payload(self, payload: list[int]) -> bool:
        """Send a 4-byte command 0x67 payload to InsydeDCHU.dll (caller holds lock)."""
        self.last_payloads.append((CMD_KB_LED, list(payload)))
        if len(self.last_payloads) > 32:
            self.last_payloads.pop(0)

        if self.dry_run:
            self.last_return_code = CMD_KB_LED
            return True

        if not self.connected or self._dll is None:
            return False

        buf = (ctypes.c_ubyte * len(payload))(*payload)
        try:
            ret = int(self._dll.SetDCHU_Data(CMD_KB_LED, buf, len(payload)))
            self.last_return_code = ret
            if ret not in (CMD_KB_LED, 0):
                self.last_error = f"SetDCHU_Data beklenmeyen kod döndürdü: {ret}"
                return False
            self.last_error = None
            return True
        except Exception as exc:
            self.last_error = f"Donanım komutu gönderilemedi: {exc}"
            return False

    def set_color(self, r: int, g: int, b: int, force: bool = True) -> bool:
        """Set static single-zone RGB color. Enforces rate limit when force=False."""
        payload = build_color_payload(r, g, b)
        with self._lock:
            now = time.monotonic()
            if not force and self.min_interval > 0 and (now - self._last_color_ts) < self.min_interval:
                return True
            ok = self._send_payload(payload)
            if ok:
                self._last_color_ts = now
            return ok

    def set_brightness_percent(self, percent: int | float, force: bool = True) -> bool:
        """Set brightness percentage (0..100 -> 0..191). Enforces rate limit when force=False."""
        payload = build_brightness_payload(percent)
        with self._lock:
            now = time.monotonic()
            if (
                not force
                and self.min_interval > 0
                and (now - self._last_brightness_ts) < self.min_interval
            ):
                return True
            ok = self._send_payload(payload)
            if ok:
                self._last_brightness_ts = now
            return ok

    def set_power(
        self,
        on: bool,
        last_brightness_percent: int,
        last_rgb: Tuple[int, int, int],
    ) -> bool:
        """Turn keyboard LEDs on or off cleanly while preserving the chosen color."""
        if not on:
            return self.set_brightness_percent(0, force=True)
        r, g, b = last_rgb
        ok_color = self.set_color(r, g, b, force=True)
        ok_bright = self.set_brightness_percent(last_brightness_percent, force=True)
        return ok_color and ok_bright
