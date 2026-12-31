"""Combined presets and normal exit. No real helper, display or hardware."""

from dataclasses import replace
import json
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from vane import config, hardware, presets
from vane.backends.limits import Control
from vane.backends.registry import Report


LIGHT = dict(op="zones", colors=["aaff00", "abc123", "000000", "eeeeee"], brightness=71)
ITEM = dict(fan=[40, 0], battery=True, profile="Performance", lighting=LIGHT)


def machine():
    report = Report("Acer", "Predator PHN16-71", "", "", "linuwu_sense", "", "predator_sense")
    for op in ("profile", "battery", "zones", "fan"):
        report.add(op, "fixture", "control")
    return hardware.State(report.model, True, (), hardware.FAN_FILES[0], (55, 68),
                          {"Quiet": "quiet", "Performance": "balanced-performance"},
                          "balanced", True, "platform", limiter=False, report=report)


class PreferenceTest(unittest.TestCase):
    def test_v1_preferences_and_explicit_opt_in_round_trip(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}):
            legacy = dict(version=1, theme="Light", custom=[54, 67], rgb={"Warm": LIGHT})
            config.path().parent.mkdir()
            config.path().write_text(json.dumps(legacy))
            data = config.load()
            self.assertEqual({key: data[key] for key in legacy}, legacy)
            self.assertEqual(data["workflows"], {})
            self.assertIs(data["restore"], False)
            self.assertEqual(json.loads(config.path().read_text()), legacy)
            data.update(restore=True, workflows={"Desk": ITEM})
            config.save(data)
            self.assertEqual(config.load(), data)

    def test_names_bounds_and_untrusted_items(self):
        bad = {"": ITEM, " bad": ITEM, "x" * 33: ITEM, "line\nbreak": ITEM,
               "unsafe": {"fan": [25, 60]}, "arbitrary": {"path": "/sys"},
               "nested": {"lighting": dict(LIGHT, command="unsupported")}, "valid": ITEM}
        cleaned = config.clean(dict(version=1, restore=1, workflows=bad))
        self.assertIs(cleaned["restore"], False)
        self.assertEqual(cleaned["workflows"], {"valid": ITEM})
        self.assertEqual(presets.clean([ITEM]), {})
        self.assertEqual(len(presets.clean({str(i): ITEM for i in range(30)})), presets.LIMIT)


class PlanTest(unittest.TestCase):
    def test_preview_matches_ordered_requests(self):
        actions = presets.plan(ITEM, machine())
        self.assertEqual([r for _, r in actions], [
            dict(op="profile", mode="Performance"), dict(op="battery", enabled=True),
            LIGHT, dict(op="fan", cpu=40, gpu=0, confirmed=False)])
        self.assertIn("#aaff00", actions[2][0])
        self.assertIn("CPU 40%", actions[3][0])
        self.assertIn("GPU Auto", actions[3][0])

    def test_unsafe_or_malformed_settings_rejected(self):
        for item in ({}, {"profile": "Turbo"}, {"battery": 1}, {"brightness": True},
                     {"lighting": LIGHT, "brightness": 1}, {"fan": [True, 0]},
                     {"fan": [0, 39]}, {"fan": [0, 101]}, {"fan": [60]},
                     {"profile": "Quiet", "fan": [0, 50]}, dict(ITEM, confirmed=True)):
            with self.subTest(item=item), self.assertRaises(ValueError):
                presets.plan(item, machine())
        self.assertEqual(len(presets.plan(dict(profile="Quiet", fan=[0, 0]), machine())), 2)

    def test_whole_plan_rejected_if_one_step_unavailable(self):
        for delta in (dict(ac=False), dict(ac=None), dict(controller=None), dict(applied=None),
                      dict(limiter=None), dict(report=None)):
            with self.subTest(delta=delta), self.assertRaises((ValueError, RuntimeError)):
                presets.plan(ITEM, replace(machine(), **delta))
        state = machine()
        state.report.add("zones", "another provider", "control")
        with self.assertRaises(ValueError):
            presets.plan(ITEM, state)

    def test_brightness_uses_current_device_limits_and_readback(self):
        state = machine()
        state.report.add("brightness", "LED", "control")
        state.report.extras["controls"] = (Control("brightness", "Keyboard", 1, (0, 1, 2)),)
        (_, request), = presets.plan({"brightness": 2}, state)
        self.assertEqual(request, dict(op="brightness", value=2, before=1, index=0))
        with self.assertRaises(ValueError):
            presets.plan({"brightness": 3}, state)


class ExecutionTest(unittest.TestCase):
    def setUp(self):
        self.win = Mock(closed=False, busy=True, state=machine())
        self.win.session.unlocked = True
        self.child = self.win.session.child
        self.page = Mock(win=self.win)
        self.actions = presets.plan(ITEM, self.win.state)

    def start(self, ok=True):
        from vane.preset_ui import PresetPage
        PresetPage.execute(self.page, self.actions, self.child, ok)

    def reply(self, status):
        self.win.session.request.call_args.args[1](status, "")

    def test_unconfirmed_step_stops_and_reports_partial_completion(self):
        self.start()
        self.win.session.request.assert_called_once()
        self.reply("confirmed")
        self.reply("submitted")
        self.assertEqual([c.args[0] for c in self.win.session.request.call_args_list],
                         [r for _, r in self.actions[:2]])
        self.win.remember.assert_called_once_with(self.actions[0][1])
        summary = self.page.outcome.set_text.call_args.args[0]
        self.assertIn("1 of 4 confirmed", summary)
        self.assertIn(self.actions[1][0], summary)
        self.assertFalse(self.win.busy)
        self.win.manual_refresh.assert_called_once()

    def test_session_replaced_between_steps(self):
        self.start()
        self.win.session.child = object()
        self.reply("confirmed")
        self.win.session.request.assert_called_once()
        self.assertFalse(self.win.busy)
        self.assertIn("1 of 4 confirmed", self.page.outcome.set_text.call_args.args[0])

    def test_changed_preflight_never_sends_first_request(self):
        self.start(ok=False)
        self.win.session.request.assert_not_called()
        self.assertFalse(self.win.busy)

    def test_saved_preset_does_not_run_on_initial_or_subsequent_read(self):
        from vane.ui import Window
        win = self.win
        win.config = config.clean(dict(version=1, startup=True, restore=True, workflows={"Desk": ITEM}))
        win.initial = win.available = True
        win.busy = win.paused = win.exiting = win.pending_refresh = False
        win.signature = ()
        win.saved_target = None
        Window.receive(win, win.state, "")
        Window.receive(win, win.state, "")
        win.session.start.assert_called_once()
        win.session.request.assert_not_called()
        win.submit.assert_not_called()
        win.workflows.execute.assert_not_called()
        self.assertIsNone(win.saved_target)


class RestoreTest(unittest.TestCase):
    def test_only_matching_confirmed_manual_targets_are_restorable(self):
        state = machine()
        saved = state.controller, state.ac, state.applied
        self.assertTrue(presets.restorable(saved, state))
        self.assertFalse(presets.restorable(None, state))
        for delta in (dict(ac=False), dict(ac=None), dict(applied=(44, 68)), dict(applied=None),
                      dict(controller=hardware.FAN_FILES[1]), dict(report=None)):
            with self.subTest(delta=delta):
                self.assertFalse(presets.restorable(saved, replace(state, **delta)))
        self.assertFalse(presets.restorable((state.controller, True, (0, 0)),
                                            replace(state, applied=(0, 0))))
        state.report.capabilities.clear()
        self.assertFalse(presets.restorable(saved, state))

    def test_normal_exit_requires_opt_in_and_rechecks_child(self):
        from vane.ui import Window
        win = Mock(state=machine(), exiting=False, config={"restore": False}, writable=True)
        win.session.unlocked = True
        Window.remember(win, dict(op="fan", cpu=55, gpu=68))
        with patch("vane.ui.Thread") as thread:
            self.assertFalse(Window.on_close(win))
            thread.assert_not_called()
            win.config["restore"] = True
            self.assertTrue(Window.on_close(win))
            thread.return_value.start.assert_called_once()
        Window.restore(win, object(), win.state)
        win.session.request.assert_not_called()
        self.assertIsNone(win.saved_target)

    def test_only_automatic_requested_and_close_waits_for_confirmation(self):
        from vane.ui import Window
        win = Mock(state=machine(), exiting=True)
        win.session.unlocked = True
        Window.remember(win, dict(op="fan", cpu=55, gpu=68))
        with patch("vane.ui.GLib.idle_add") as idle:
            Window.restore(win, win.session.child, win.state)
            request, finish = win.session.request.call_args.args
            self.assertEqual(request, dict(op="fan", cpu=0, gpu=0, confirmed=False))
            idle.assert_not_called()
            finish("confirmed", "")
            idle.assert_called_once_with(win.close)
        self.assertIsNone(win.saved_target)
