"""Keyboard parsing, capabilities and isolated GTK previews. No hardware writes."""

from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from vane.keyboard import (KeyboardState, MAX_PRESETS, clean_presets, hex_color,
                           read_keyboard, valid_effect, valid_preset)


class KeyboardDataTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.model = self.root / "class/dmi/id/product_name"
        self.model.parent.mkdir(parents=True)
        self.model.write_text("Predator PHN16-71\n")
        self.model.with_name("sys_vendor").write_text("Acer")
        module = self.root / "module/linuwu_sense"
        module.mkdir(parents=True)
        (module / "initstate").write_text("live")
        platform = self.root / "devices/platform/acer-wmi"
        (platform / "driver").mkdir(parents=True)
        (platform / "driver/module").symlink_to(module)
        self.timeout = platform / "predator_sense/backlight_timeout"
        self.timeout.parent.mkdir()
        keys = platform / "four_zoned_kb"
        keys.mkdir()
        self.zones = keys / "per_zone_mode"
        self.effect = keys / "four_zone_mode"

    def test_readback_and_channel_order(self):
        self.timeout.write_text("0")
        self.zones.write_text("ABE204,002040,070809,AA00CC,100\n")
        self.effect.write_text("0,0,100,0,1,2,3")
        state = read_keyboard(self.root)
        self.assertTrue(state.supported)
        self.assertIs(state.timeout, False)
        self.assertEqual(state.current, {"op": "zones", "colors": [
            "abe204", "002040", "070809", "aa00cc"], "brightness": 100})
        self.effect.write_text("3,7,20,1,0,0,0")
        self.timeout.write_text("1")
        state = read_keyboard(self.root)
        self.assertEqual(state.current, {"op": "effect", "values": [3, 7, 20, 1, 0, 0, 0]})
        self.assertIs(state.timeout, True)

    def test_missing_or_unverified(self):
        self.assertFalse(read_keyboard(self.root).supported)
        self.zones.write_text("010203,040506,070809,001122,90")
        self.model.write_text("Predator PHN16-73")
        state = read_keyboard(self.root)
        self.assertFalse(state.supported)
        self.assertTrue(state.zones_available)
        self.assertIsNone(state.current)

    def test_known_timeout_only_with_live_driver(self):
        self.timeout.write_text("1")
        self.model.write_text("Other")
        state = read_keyboard(self.root)
        self.assertFalse(state.supported)
        self.assertIs(state.timeout, True)
        (self.root / "module/linuwu_sense/initstate").write_text("going")
        self.assertIsNone(read_keyboard(self.root).timeout)

    def test_malformed_readback(self):
        self.timeout.write_text("-1")
        for value in ("010203,040506,070809,001122,101", "FF0000,000000,20", "na"):
            self.zones.write_text(value)
            self.effect.write_text("1,2,3,4,5,6,7")
            state = read_keyboard(self.root)
            self.assertIsNone(state.current)
            self.assertIsNone(state.timeout)

    def test_strict_hex_and_preset(self):
        self.assertEqual(hex_color("#ffABcc"), "ffabcc")
        for raw in ("123", "#abc12300", "123456;", "abcdef\n#", 123456, True, None):
            self.assertIsNone(hex_color(raw))
        base = dict(op="zones", brightness=100, colors=["112233"] * 4)
        self.assertTrue(valid_preset(base))
        for patch in (dict(brightness=True), dict(brightness=101), dict(colors=["fff"] * 4),
                      dict(colors=["ffffff"] * 5), dict(op="timeout"), dict(path="/tmp/test")):
            self.assertFalse(valid_preset({**base, **patch}))

    def test_effect_parameters(self):
        for mode in range(1, 8):
            spec = [mode, 0 if mode == 1 else 9, 100, 2 if mode in (3, 4) else 0,
                    *([0, 0, 0] if mode in (2, 3) else [255, 190, 90])]
            self.assertTrue(valid_effect(spec))
        for invalid in ([0, 0, 50, 0, 0, 0, 0], [1, 5, 50, 0, 0, 0, 0],
                        [2, 1, 50, 0, 1, 0, 0], [3, 4, 50, 0, 0, 0, 0],
                        [4, 4, 50, 3, 0, 0, 0], [5, 10, 50, 0, 0, 0, 0],
                        [6, 1, 101, 0, 0, 0, 0], [7, 4, 80, 0, 0, 256, 0],
                        [8, 4, 50, 0, 0, 0, 0], [False] * 7, [1] * 6):
            self.assertFalse(valid_effect(invalid))

    def test_custom_preset_sanitization(self):
        draft = dict(op="effect", values=[5, 2, 90, 0, 100, 100, 100])
        raw = {"": draft, " leading": draft, "bad\nname": draft, "valid": draft,
               "oversized" * 4: draft, "invalid": dict(op="zones")}
        self.assertEqual(clean_presets(raw), {"valid": draft})
        self.assertEqual(clean_presets(["bad"]), {})
        self.assertEqual(len(clean_presets({str(n): draft for n in range(100)})), MAX_PRESETS)


@unittest.skipUnless(os.getenv("VANE_TEST_GTK") == "1", "requires isolated GTK display")
class KeyboardPageTests(unittest.TestCase):
    def setUp(self):
        from vane.keyboard_ui import KeyboardPage
        self.window = Mock(config={"rgb": {}})
        self.page = KeyboardPage(self.window)
        self.state = KeyboardState(True, True, True, ("010203", "040506", "070809", "0a0b0c"),
                                   100, (0, 0, 100, 0, 0, 0, 0), False)
        self.page.refresh(self.state, True)

    def test_preview_only_and_readback(self):
        page = self.page
        self.assertEqual(page.request(), self.state.current)
        self.assertFalse(page.apply.get_sensitive())
        page.zone_buttons[2].emit("clicked")
        page.hex.set_text("#abcdef")
        page.level.set_value(73)
        page.refresh(self.state, False)
        self.assertFalse(page.apply.get_sensitive())
        page.apply_lighting()
        self.window.submit.assert_not_called()
        page.refresh(self.state, True)
        page.apply.emit("clicked")
        request = dict(op="zones", colors=["010203", "040506", "abcdef", "0a0b0c"], brightness=73)
        self.assertEqual(self.window.submit.call_args.args[0], request)
        self.assertTrue(page.dirty)
        page.refresh(replace(self.state, colors=tuple(request["colors"]), brightness=73), True)
        self.assertFalse(page.dirty)
        self.assertFalse(page.apply.get_sensitive())

    def test_color_spread_off_timeout(self):
        page = self.page
        for invalid in ("#abcg", "#abcdef80"):
            page.hex.set_text(invalid)
            self.assertFalse(page.apply.get_sensitive())
        page.hex.set_text("#99CCFF")
        page.all_zones.emit("clicked")
        self.assertEqual(page.request()["colors"], ["99ccff"] * 4)
        page.power.set_active(False)
        self.assertEqual(page.request()["brightness"], 0)
        page.timeout.set_active(True)
        self.window.submit.assert_not_called()
        page.timeout_apply.emit("clicked")
        self.assertEqual(self.window.submit.call_args.args[0], {"op": "timeout", "enabled": True})
        page.refresh(replace(self.state, timeout=True), True)
        self.assertFalse(page.timeout_apply.get_sensitive())

    def test_effect_and_preset_round_trip(self):
        page = self.page
        for mode in range(8):
            page.effect.set_selected(mode)
            self.assertTrue(valid_preset(page.request()))
            self.assertEqual(page.motion.get_visible(), mode >= 2)
            self.assertEqual(page.direction.get_visible(), mode in (3, 4))
        page.name.set_text("Meteor night")
        page.effect.set_selected(6)
        request = page.request()
        page.save_button.emit("clicked")
        self.assertEqual(self.window.config["rgb"]["Meteor night"], request)
        page.static("abc123")
        page.load.emit("clicked")
        self.assertEqual(page.request(), request)
        page.remove.emit("clicked")
        self.assertEqual(self.window.config["rgb"], {})
        self.window.submit.assert_not_called()
