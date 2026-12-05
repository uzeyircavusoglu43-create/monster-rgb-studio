"""Unit, tray, and live hardware verification tests for Monster RGB Studio."""

from __future__ import annotations

import argparse
import ctypes
import os
import tempfile
import tkinter as tk
import unittest

from app import MonsterRGBApp
from hardware import (
    CMD_KB_LED,
    FACTORY_MAX_BRIGHTNESS,
    ClevoRGBController,
    brightness_percent_to_hw,
    build_brightness_payload,
    build_color_payload,
    detect_system_model,
    format_system_model,
)
from palettes import (
    BASE_EFFECT_STYLES,
    NEBULA_STOPS,
    PRESET_COLORS,
    SUPERNOVA_STOPS,
    VALID_MODES,
    ConfigManager,
    evaluate_custom_effect,
    hex_to_rgb,
    interpolate_stops,
    normalize_hex,
    rgb_to_hex,
)
from tray import NOTIFYICONDATAW, SingleInstanceGuard, SystemTrayIcon, ensure_app_icon


class HardwareAndPaletteUnitTests(unittest.TestCase):
    """Offline unit tests verifying safe protocol boundaries, 20 presets, tray, and UI."""

    def test_brightness_clamping_and_factory_max(self) -> None:
        self.assertEqual(FACTORY_MAX_BRIGHTNESS, 0xBF)
        self.assertEqual(brightness_percent_to_hw(-10), 0)
        self.assertEqual(brightness_percent_to_hw(0), 0)
        self.assertEqual(brightness_percent_to_hw(100), 191)
        self.assertEqual(brightness_percent_to_hw(200), 191)
        self.assertEqual(build_brightness_payload(100), [191, 0x00, 0x00, 0xF4])
        self.assertEqual(build_brightness_payload(-5), [0, 0x00, 0x00, 0xF4])
        self.assertEqual(build_brightness_payload(999), [191, 0x00, 0x00, 0xF4])

    def test_grb_byte_order(self) -> None:
        r, g, b = hex_to_rgb("#FF0080")
        self.assertEqual((r, g, b), (0xFF, 0x00, 0x80))
        self.assertEqual(build_color_payload(r, g, b), [0x00, 0xFF, 0x80, 0xF0])
        self.assertEqual(build_color_payload(300, -5, 128), [0, 255, 128, 0xF0])

    def test_presets_validity_uniqueness_and_exact_20(self) -> None:
        expected = {
            "Parlak Beyaz": "#FFFFFF",
            "Kırık Beyaz": "#F2F2F2",
            "Beyaz Duman": "#F5F5F5",
            "Fildişi": "#FFFFF0",
            "Gümüş": "#C0C0C0",
            "Barut Grisi": "#708090",
            "Koyu Barut Grisi": "#2F4F4F",
            "Kraliyet Mavisi": "#4169E1",
            "Gece Mavisi": "#191970",
            "Lacivert": "#000080",
            "Deniz Yeşili": "#2E8B57",
            "Koyu Yeşil": "#008000",
            "Olive": "#808000",
            "Altın": "#FFD700",
            "Ateş Turuncusu": "#FF5F00",
            "Neon Kırmızı": "#FF1428",
            "Kızıl": "#DC143C",
            "Bordo": "#800000",
            "Kozmik Magenta": "#B90A5F",
            "Orkide Moru": "#DA70D6",
        }
        self.assertEqual(len(PRESET_COLORS), 20)

        by_name = {}
        seen_hex = set()
        for item in PRESET_COLORS:
            name = item["name"].strip()
            self.assertTrue(name, f"Empty preset name in {item}")
            norm = normalize_hex(item["hex"])
            self.assertIsNotNone(norm, f"Invalid hex in {item}")
            self.assertNotIn(norm, seen_hex, f"Duplicate hex {norm}")
            seen_hex.add(norm)
            by_name[name] = norm

        self.assertEqual(by_name, expected)

    def test_interpolate_stops(self) -> None:
        self.assertEqual(interpolate_stops(SUPERNOVA_STOPS, 0.0), (255, 255, 255))
        self.assertEqual(interpolate_stops(SUPERNOVA_STOPS, 1.0 / len(SUPERNOVA_STOPS)), (255, 215, 0))
        self.assertEqual(interpolate_stops(NEBULA_STOPS, 0.0), (25, 25, 112))
        self.assertEqual(interpolate_stops(NEBULA_STOPS, 0.5), (218, 112, 214))
        for t in (0.0, 0.17, 0.35, 0.62, 0.99):
            rgb = interpolate_stops(SUPERNOVA_STOPS, t)
            self.assertTrue(all(0 <= c <= 255 for c in rgb))

    def test_custom_effect_evaluator(self) -> None:
        self.assertEqual(len(VALID_MODES), 7)
        self.assertIn("custom", VALID_MODES)
        self.assertEqual(len(BASE_EFFECT_STYLES), 6)

        for color_list in (
            ["#FFFFFF"],
            ["#4169E1", "#DC143C"],
            ["#FFFFFF", "#FFD700", "#FF5F00", "#B90A5F"],
        ):
            for style in BASE_EFFECT_STYLES:
                for phase in (0.0, 1.2, 3.14, 5.5):
                    r, g, b = evaluate_custom_effect(style, color_list, phase)
                    self.assertTrue(0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255)

        self.assertEqual(evaluate_custom_effect("static", ["#FFD700", "#008000"], 2.5), (255, 215, 0))

    def test_config_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            mgr = ConfigManager(cfg_path)

            defaults = mgr.load()
            self.assertEqual(defaults["color"], "#4169E1")
            self.assertEqual(defaults["secondary_color"], "#FFFFFF")
            self.assertEqual(defaults["brightness"], 100)
            self.assertEqual(defaults["custom_effect_base"], "nebula")
            self.assertEqual(defaults["custom_effect_colors"], ["#4169E1", "#DA70D6", "#FFFFFF"])
            self.assertTrue(defaults["power"])

            for mode in ("supernova", "nebula", "dual", "custom"):
                saved_ok = mgr.save(
                    {
                        "color": "#ffd700",
                        "secondary_color": "#191970",
                        "brightness": 75,
                        "power": True,
                        "mode": mode,
                        "speed": 6,
                        "favorites": [{"name": "Gölge", "hex": "#dc143c"}],
                        "custom_effect_base": "supernova",
                        "custom_effect_colors": ["#ffffff", "#ff5f00", "invalid", "#b90a5f"],
                    }
                )
                self.assertTrue(saved_ok)

                reloaded = mgr.load()
                self.assertEqual(reloaded["color"], "#FFD700")
                self.assertEqual(reloaded["secondary_color"], "#191970")
                self.assertEqual(reloaded["brightness"], 75)
                self.assertEqual(reloaded["mode"], mode)
                self.assertEqual(reloaded["speed"], 6)
                self.assertEqual(reloaded["favorites"], [{"name": "Gölge", "hex": "#DC143C"}])
                self.assertEqual(reloaded["custom_effect_base"], "supernova")
                self.assertEqual(reloaded["custom_effect_colors"], ["#FFFFFF", "#FF5F00", "#B90A5F"])

    def test_tray_icon_file_and_structs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ico_path = os.path.join(tmp, "icon.ico")
            out_path = ensure_app_icon(ico_path)
            self.assertEqual(out_path, ico_path)
            self.assertTrue(os.path.isfile(ico_path))
            with open(ico_path, "rb") as fh:
                header = fh.read(6)
            self.assertEqual(header, b"\x00\x00\x01\x00\x01\x00")

            nid = NOTIFYICONDATAW()
            self.assertGreater(ctypes.sizeof(nid), 900)
            tray = SystemTrayIcon(
                tooltip="Test Tray",
                icon_path=ico_path,
                on_show=lambda: None,
                on_toggle_power=lambda: None,
                on_exit=lambda: None,
                get_power_state=lambda: True,
            )
            self.assertFalse(tray.running)

    def test_single_instance_mutex(self) -> None:
        mutex_name = f"Local\\MonsterRGBStudio_TestMutex_{os.getpid()}"
        g1 = SingleInstanceGuard(mutex_name)
        g2 = SingleInstanceGuard(mutex_name)
        try:
            self.assertTrue(g1.acquire())
            self.assertFalse(g2.acquire())
        finally:
            g1.release()

        try:
            self.assertTrue(g2.acquire())
        finally:
            g2.release()

    def test_detect_and_format_system_model(self) -> None:
        self.assertEqual(format_system_model("MONSTER", "ABRA A7 V16.2"), "MONSTER ABRA A7 V16.2")
        self.assertEqual(
            format_system_model("MONSTER", "MONSTER TULPAR T7 V25.1"),
            "MONSTER TULPAR T7 V25.1",
        )
        self.assertEqual(
            format_system_model("To be filled by O.E.M.", "System Product Name", "NP70PNP"),
            "NP70PNP",
        )
        self.assertEqual(format_system_model("", "", ""), "Clevo RGB PC")
        self.assertTrue(bool(detect_system_model().strip()))

    def test_dry_run_controller_and_studio_gui_smoke(self) -> None:
        ctrl = ClevoRGBController(dry_run=True)
        self.assertTrue(ctrl.set_color(0x41, 0x69, 0xE1))
        self.assertEqual(ctrl.last_payloads[-1], (CMD_KB_LED, [0x69, 0x41, 0xE1, 0xF0]))
        self.assertTrue(ctrl.set_brightness_percent(100))
        self.assertEqual(ctrl.last_payloads[-1], (CMD_KB_LED, [191, 0, 0, 0xF4]))

        with tempfile.TemporaryDirectory() as tmp:
            mgr = ConfigManager(os.path.join(tmp, "gui_cfg.json"))
            root = tk.Tk()
            root.withdraw()
            try:
                gui = MonsterRGBApp(root, ctrl, mgr, enable_tray=False)
                root.update_idletasks()
                self.assertIn(gui.device_model, root.title())
                self.assertEqual(len(gui._orb_tiles), 20)
                self.assertEqual(len(gui._effect_cards), 7)
                self.assertLessEqual(root.winfo_reqheight(), 660)

                for tab in ("studio", "effects", "colors"):
                    gui._switch_tab(tab)
                    root.update_idletasks()

                for pname, phex in (
                    ("Kraliyet Mavisi", "#4169E1"),
                    ("Parlak Beyaz", "#FFFFFF"),
                    ("Kozmik Magenta", "#B90A5F"),
                ):
                    gui._on_preset_selected({"name": pname, "hex": phex})
                    self.assertEqual(gui.active_hex, phex)

                gui._switch_tab("studio")
                gui.fav_name_var.set("Test Favori")
                gui._add_favorite()
                self.assertEqual(len(gui.favorites), 1)
                self.assertEqual(len(gui._orb_tiles), 21)
                gui._on_delete_favorite(gui.favorites[0])
                self.assertEqual(len(gui.favorites), 0)
                self.assertEqual(len(gui._orb_tiles), 20)

                gui._switch_tab("effects")
                for mode in ("breathe", "dual", "supernova", "nebula", "rainbow"):
                    gui._set_mode(mode)
                    gui._anim_tick()

                gui._set_mode("custom")
                gui._add_custom_effect_color("#FFD700")
                self.assertEqual(len(gui.custom_effect_colors), 4)
                gui._remove_custom_effect_color(0)
                self.assertEqual(len(gui.custom_effect_colors), 3)
                for base_style in BASE_EFFECT_STYLES:
                    gui._set_custom_effect_base(base_style)
                    root.update_idletasks()
                    self.assertLessEqual(root.winfo_reqheight(), 660)
                    gui._anim_tick()

                gui._set_mode("static")

                gui._set_brightness(75, final=True)
                self.assertEqual(gui.brightness_pct, 75)
                gui._toggle_power()
                self.assertFalse(gui.power_on)
                gui._toggle_power()
                self.assertTrue(gui.power_on)

                gui._hide_to_tray()
                gui._restore_from_tray()
                gui._exit_completely()
            finally:
                try:
                    root.destroy()
                except tk.TclError:
                    pass


def run_live_hardware_verification() -> int:
    """Verify real InsydeDCHU.dll communication without exceeding factory limits."""
    print(f"=== Canlı Donanım Doğrulama ({detect_system_model()}) ===")
    ctrl = ClevoRGBController(dry_run=False)
    print(f"DLL Yolu   : {ctrl.dll_path}")
    print(f"Bağlı mı   : {ctrl.connected}")

    if not ctrl.connected:
        print(f"HATA: {ctrl.last_error}")
        return 1

    ok_bright = ctrl.set_brightness_percent(100, force=True)
    ret_bright = ctrl.last_return_code
    print(f"Parlaklık %100 (0xBF) -> ok={ok_bright}, ret={ret_bright} (beklenen 103)")
    if not ok_bright or ret_bright != 103:
        print(f"HATA: Parlaklık komutu başarısız: {ctrl.last_error}")
        return 1

    r, g, b = hex_to_rgb("#4169E1")  # Kraliyet Mavisi
    ok_color = ctrl.set_color(r, g, b, force=True)
    ret_color = ctrl.last_return_code
    print(f"Renk Kraliyet Mavisi ({rgb_to_hex(r, g, b)}) -> ok={ok_color}, ret={ret_color} (beklenen 103)")
    if not ok_color or ret_color != 103:
        print(f"HATA: Renk komutu başarısız: {ctrl.last_error}")
        return 1

    print("BAŞARILI: Donanım komutları doğrulandı, klavye Kraliyet Mavisi (%100) olarak ayarlandı.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Monster RGB Studio Testleri")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--unit", action="store_true", help="Birim testlerini çalıştır")
    group.add_argument("--live", action="store_true", help="Gerçek donanım doğrulaması yap")
    args = parser.parse_args()

    if args.live:
        return run_live_hardware_verification()

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(HardwareAndPaletteUnitTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
