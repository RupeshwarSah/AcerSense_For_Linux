"""Opt-in GTK integration tests. Run with VANE_TEST_GTK=1 on a private display."""

from dataclasses import replace
import os
import unittest
from unittest.mock import patch, Mock

from vane import hardware as hw


@unittest.skipUnless(os.getenv("VANE_TEST_GTK") == "1", "requires isolated GTK display")
class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from vane.ui import Vane
        cls.app = Vane()
        from gi.repository import Gio
        cls.app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
        cls.app.register()

    def setUp(self):
        from vane.ui import Window
        from vane import config
        for target, value in (("vane.session.installed", False), ("vane.config.save", None),
                              ("vane.config.load", config.clean({})), ("vane.session.DesktopWatch", Mock())):
            mocker = patch(target, return_value=value)
            mocker.start()
            self.addCleanup(mocker.stop)
        with patch.object(Window, "poll", return_value=True):
            self.window = Window(self.app)
        self.addCleanup(self.window.close)
        self.state = hw.State("Example", True, (hw.Fan("CPU fan", 1278, 0, 49),
                                               hw.Fan("GPU fan", 1320, 1)),
                              hw.FAN_FILES[0], (0, 0),
                              hw.platform_modes(["quiet", "balanced", "balanced-performance"], True),
                              "balanced", True, "platform")
        self.window.session.unlocked = True
        self.window.receive(self.state, "")
        self.window.present()

    def test_presets_and_sliders_are_preview_only(self):
        win = self.window
        with patch("subprocess.Popen") as popen, patch("subprocess.run") as run:
            for name, value in (("High", 100), ("Automatic", 0)):
                win.presets[name].emit("clicked")
                self.assertEqual([c.scale.get_value() for c in win.cards], [value, value])
                self.assertEqual(win.command.get_text(),
                                 hw.fan_command(self.state.controller, [value, value]))
            self.assertFalse(win.cards[0].scale.get_sensitive())
            win.presets["Custom"].emit("clicked")
            self.assertTrue(win.cards[0].scale.get_sensitive())
            win.cards[0].scale.set_value(24)
            win.cards[1].scale.set_value(64)
            win.receive(self.state, "")
            self.assertEqual(win.fans.targets, (24, 64))
            self.assertIn("24,64", win.command.get_text())
            self.assertTrue(win.presets["Custom"].has_css_class("chosen"))
            run.assert_not_called()
            popen.assert_not_called()

    def test_copy_and_open(self):
        from vane.ui import GLib
        win = self.window
        win.prepare("Custom")
        for card in win.cards:
            card.scale.set_value(55)
        with patch.object(hw, "inspect_system", return_value=self.state):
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
        with patch.object(hw, "inspect_system", return_value=self.state), patch("vane.terminal.open_terminal") as launch:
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
        self.window.prepare("Custom")
        for card in self.window.cards:
            card.scale.set_value(55)
        self.window.receive(replace(self.state, applied=(55, 55)), "")
        self.assertFalse(self.window.fans.dirty)
        self.window.receive(self.state, "")
        self.assertEqual(self.window.fans.targets, (0, 0))
        self.assertTrue(self.window.presets["Automatic"].has_css_class("chosen"))

    def test_mode_button_waits_for_confirmed_profile(self):
        from vane.ui import GLib
        win = self.window
        new_state = replace(self.state, current="balanced-performance")
        loop = GLib.MainLoop()
        original = win.receive

        def receive(state, error, *extra):
            original(state, error, *extra)
            loop.quit()
            return False

        with patch.object(win.session, "request") as change, \
             patch("vane.hardware.inspect_system", return_value=new_state), \
             patch.object(win.monitor, "sample", return_value=win.snapshot), \
             patch("vane.keyboard.read_keyboard", return_value=None), \
             patch.object(win, "receive", side_effect=receive):
            win.options["Performance"][0].emit("clicked")
            self.assertTrue(win.busy)
            self.assertFalse(win.options["Quiet"][0].get_sensitive())
            self.assertEqual(change.call_args.args[0], {"op": "profile", "mode": "Performance"})
            change.call_args.args[1]("confirmed", "")
            deadline = GLib.timeout_add(1500, loop.quit)
            loop.run()
            self.assertFalse(win.busy)
            self.assertEqual(win.state.selected, "Performance")
            self.assertTrue(win.options["Performance"][0].has_css_class("chosen"))
            GLib.source_remove(deadline)

    def test_session_locked_and_preview(self):
        win = self.window
        win.session.unlocked = False
        win.auth_changed("")
        win.prepare("High")
        self.assertFalse(win.apply.get_sensitive())
        self.assertFalse(win.options["Quiet"][0].get_sensitive())
        self.assertEqual(win.fans.targets, (100, 100))
        self.assertEqual(win.state.applied, (0, 0))
        with patch.object(win.session, "request") as req:
            win.apply_fans()
            win.select_mode("Quiet")
            req.assert_not_called()

    def test_low_speed_confirmation(self):
        from vane.ui import Gtk
        win = self.window
        win.prepare("Custom")
        win.cards[0].scale.set_value(35)
        win.cards[1].scale.set_value(77)
        with patch.object(win.session, "request") as req:
            for response in (Gtk.ResponseType.CANCEL, Gtk.ResponseType.ACCEPT):
                win.apply_fans()
                req.assert_not_called()
                d = next(w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.MessageDialog))
                d.response(response)
            self.assertEqual(req.call_args.args[0], dict(op="fan", cpu=35, gpu=77, confirmed=True))

    def test_quiet_resets_fans_and_keeps_custom(self):
        win = self.window
        win.receive(replace(self.state, applied=(50, 63)), "")
        win.receive(replace(self.state, current="quiet"), "")
        self.assertEqual(win.fans.editing, "Automatic")
        self.assertEqual(win.fans.custom, (50, 63))
        win.prepare("Custom")
        self.assertEqual(win.fans.targets, (50, 63))

    def test_no_automatic_battery_operation(self):
        win = self.window
        with patch.object(win.session, "request") as req:
            win.receive(replace(self.state, limiter=True), "")
            req.assert_not_called()
            win.battery.protection.set_active(False)
            req.assert_called_once()
            self.assertEqual(req.call_args.args[0], dict(op="battery", enabled=False))
            self.assertTrue(win.state.limiter)

    def test_authentication_startup_and_resume(self):
        win = self.window
        win.initial = win.available = True
        with patch.object(win.session, "start") as start, patch.object(win.session, "request") as req:
            win.receive(self.state, "")
            win.receive(self.state, "")
            start.assert_called_once()
            req.assert_not_called()
        with patch.object(win, "manual_refresh"), patch.object(win.session, "close") as close:
            win.session.child = Mock()
            win.resume()
            close.assert_called_once()
            win.session.child = None

    def test_live_worker_does_not_block_main_loop(self):
        from vane.ui import GLib
        from threading import Event
        gate = Event()
        win = self.window
        loop = GLib.MainLoop()
        received = []
        original = win.receive

        def receive(*args):
            received.append(gate.is_set())
            original(*args)
            loop.quit()
            return False

        def sample(*args):
            gate.wait(1)
            return win.snapshot

        with patch.object(win.monitor, "sample", side_effect=sample), \
             patch("vane.hardware.inspect_system", return_value=self.state), \
             patch("vane.keyboard.read_keyboard", return_value=None), \
             patch.object(win, "receive", side_effect=receive):
            win.poll()
            self.assertTrue(win.polling)
            GLib.timeout_add(30, gate.set)
            limit = GLib.timeout_add(1800, loop.quit)
            loop.run()
            self.assertEqual(received, [True])
            GLib.source_remove(limit)

    def test_setup_dialog_cancellation_no_install(self):
        from vane.ui import Gtk
        win = self.window
        win.session.unlocked = False
        with patch("subprocess.run") as run:
            win.setup()
            d = next(w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.MessageDialog))
            d.response(Gtk.ResponseType.CANCEL)
            run.assert_not_called()

    def test_session_theme_and_view_choices(self):
        self.window.poll = Mock()
        win = self.window
        win.preference("theme", "Light")
        self.assertTrue(win.has_css_class("light"))
        win.preference("unit", "°F")
        self.assertIn("120 °F", win.cards[0].temp.get_text())
        for name in win.nav:
            win.navigate(name)
            self.assertEqual(win.stack.get_visible_child_name(), name)
        for minute in (1, 5, 15):
            win.history.select(minute)
            self.assertEqual(win.history.plots["usage"].seconds, 60 * minute)
