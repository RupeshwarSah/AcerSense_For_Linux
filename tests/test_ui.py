"""Opt-in GTK integration tests. Run with VANE_TEST_GTK=1 on a private display."""

from dataclasses import replace
import os
import unittest
from unittest.mock import patch

from vane import hardware as hw


@unittest.skipUnless(os.getenv("VANE_TEST_GTK") == "1", "requires isolated GTK display")
class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from vane.ui import Vane
        cls.app = Vane()
        cls.app.register()

    def setUp(self):
        from vane.ui import Window
        with patch.object(Window, "poll", return_value=True):
            self.window = Window(self.app)
        self.addCleanup(self.window.close)
        self.state = hw.State("Example", True, (hw.Fan("CPU fan", 1278, 0, 49),
                                               hw.Fan("GPU fan", 1320, 1)),
                              hw.FAN_FILES[0], (0, 0),
                              hw.platform_modes(["quiet", "balanced", "balanced-performance"], True),
                              "balanced", True, "platform")
        self.window.receive(self.state, "")
        self.window.present()

    def test_presets_and_sliders_are_preview_only(self):
        win = self.window
        with patch("subprocess.Popen") as popen, patch("subprocess.run") as run:
            for name, value in hw.PRESETS.items():
                win.presets[name].emit("clicked")
                self.assertEqual([c.scale.get_value() for c in win.cards], [value, value])
                self.assertEqual(win.command.get_text(),
                                 hw.fan_command(self.state.controller, [value, value]))
            win.cards[0].scale.set_value(24)
            win.cards[1].scale.set_value(64)
            win.receive(self.state, "")
            self.assertEqual(win.draft, [24, 64])
            self.assertIn("24,64", win.command.get_text())
            self.assertFalse(any(b.has_css_class("chosen") for b in win.presets.values()))
            run.assert_not_called()
            popen.assert_not_called()

    def test_copy_and_open(self):
        from vane.ui import GLib
        win = self.window
        win.set_targets(55)
        win.copy_btn.emit("clicked")
        clipboard = win.get_clipboard()
        text = []
        loop = GLib.MainLoop()

        def received(clip, result):
            text.append(clip.read_text_finish(result))
            loop.quit()

        clipboard.read_text_async(None, received)
        deadline = GLib.timeout_add(1200, loop.quit)
        loop.run()
        self.assertEqual(text, [win.command.get_text()])
        GLib.source_remove(deadline)
        with patch("vane.terminal.open_terminal") as launch:
            launch.return_value.wait.return_value = 0
            win.run_btn.emit("clicked")
            launch.assert_called_once_with(hw.FAN_FILES[0], (55, 55))

    def test_battery_and_missing_controller(self):
        win = self.window
        win.receive(replace(self.state, ac=False), "")
        self.assertFalse(win.options["Performance"][0].get_sensitive())
        self.assertFalse(win.options["Quiet"][0].get_sensitive())
        self.assertTrue(win.options["Balanced"][0].get_sensitive())
        win.receive(replace(self.state, fans=(hw.Fan("Fan", 0),), controller=None), "")
        self.assertFalse(win.console.get_visible())
        self.assertFalse(win.toolbar.get_visible())
        self.assertEqual(len(win.cards), 1)
        self.assertEqual(win.cards[0].speed.get_text(), "0")
        win.receive(replace(self.state, fans=(), controller=None), "")
        self.assertTrue(win.empty.get_visible())

    def test_driver_readback_and_manual_targets(self):
        self.window.set_targets(55)
        self.window.receive(replace(self.state, applied=(55, 55)), "")
        self.assertFalse(self.window.dirty)
        self.window.receive(self.state, "")
        self.assertEqual(self.window.draft, [0, 0])
        self.assertTrue(self.window.presets["Auto"].has_css_class("chosen"))

    def test_mode_button_waits_for_confirmed_profile(self):
        from vane.ui import GLib
        win = self.window
        new_state = replace(self.state, current="balanced-performance")
        loop = GLib.MainLoop()
        original = win.receive

        def receive(state, error):
            original(state, error)
            loop.quit()
            return False

        with patch("vane.hardware.switch_mode") as change, \
             patch("vane.hardware.inspect_system", return_value=new_state), \
             patch.object(win, "receive", side_effect=receive):
            win.options["Performance"][0].emit("clicked")
            self.assertTrue(win.switching)
            self.assertFalse(win.options["Quiet"][0].get_sensitive())
            deadline = GLib.timeout_add(1200, loop.quit)
            loop.run()
            change.assert_called_once_with("Performance")
            self.assertFalse(win.switching)
            self.assertEqual(win.state.selected, "Performance")
            self.assertTrue(win.options["Performance"][0].has_css_class("chosen"))
            GLib.source_remove(deadline)
