"""Exercise optional UI controls against in-memory models only."""

from dataclasses import replace
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from vane.backends.limits import Control
from vane.monitor import Battery


@unittest.skipUnless(os.getenv("VANE_TEST_GTK") == "1", "requires isolated GTK display")
class AdaptiveTest(unittest.TestCase):
    def setUp(self):
        from vane.adaptive import Adjustments, Telemetry
        self.window = SimpleNamespace(config={"unit": "°C"}, submit=Mock())
        self.panel = Adjustments(self.window)
        self.sensors = Telemetry(self.window)

    def test_draft_requires_explicit_apply_and_uses_choice_value(self):
        choice = Control("end", "Stop charging", 64, tuple(range(50, 101, 2)))
        self.panel.refresh([choice], True)
        row = self.panel.rows[0]
        self.assertFalse(row.apply.get_sensitive())
        row.input.set_value(2)
        self.assertEqual(row.value.get_text(), "54%")
        self.panel.refresh([choice], True)
        self.assertEqual(row.selected, 54)
        self.window.submit.assert_not_called()
        row.apply.emit("clicked")
        self.window.submit.assert_called_once_with({"op": "end", "index": 0, "before": 64, "value": 54}, "Stop charging updated.")

    def test_locked_and_stale_views_cannot_submit(self):
        choice = Control("brightness", "Keyboard light", 2, (0, 1, 2))
        self.panel.refresh([choice], True)
        row = self.panel.rows[0]
        row.input.set_selected(0)
        self.panel.refresh([choice], False)
        self.assertFalse(row.apply.get_sensitive())
        row.apply.emit("clicked")
        self.panel.refresh([choice], True)
        self.panel.refresh([replace(choice, index=1)], True)
        row.apply.emit("clicked")
        self.assertEqual(self.panel.rows[0].selected, 2)
        self.panel.refresh([replace(choice, value=1)], True)
        self.assertEqual(self.panel.rows[0].selected, 1)
        self.panel.refresh([], True)
        self.assertFalse(self.panel.get_visible())
        self.window.submit.assert_not_called()

    def test_unknown_and_string_choices(self):
        choice = Control("charge_type", "Charging policy", "Standard", ("Standard", "Long_Life"))
        self.panel.refresh([replace(choice, value="Invalid")], True)
        self.assertFalse(self.panel.get_visible())
        self.panel.refresh([choice], True)
        row = self.panel.rows[0]
        row.input.set_selected(1)
        self.window.submit.assert_not_called()
        row.apply.emit("clicked")
        self.assertEqual(self.window.submit.call_args.args[0], choice.request("Long_Life"))

    def test_dynamic_topology_and_units(self):
        pack = Battery(name="Bay", percent=0, minutes=70, health=88.5, unit="Wh", full=45)
        snap = SimpleNamespace(details=("CPU 60 °C", "GPU inactive"),
                               batteries=(Battery(), pack, Battery(name="Dock")))
        telemetry = self.sensors
        telemetry.refresh(snap)
        self.assertEqual(len(telemetry.packs), 2)
        _, _, amount, bar, body = telemetry.packs[0]
        self.assertIn("0%", amount.get_text())
        self.assertTrue(bar.get_visible())
        self.assertIn("1 h 10 min", body.get_text())
        self.assertIn("45.0 Wh", body.get_text())
        self.assertFalse(telemetry.packs[1][3].get_visible())
        telemetry.details.set_expanded(True)
        self.window.config["unit"] = "°F"
        telemetry.refresh(snap)
        self.assertEqual(telemetry.labels[0].get_text(), "CPU 140 °F")
        self.assertTrue(telemetry.details.get_expanded())
        telemetry.refresh(SimpleNamespace(details=(), batteries=(Battery(),)))
        self.assertFalse(telemetry.get_visible())
        self.assertFalse(telemetry.packs)
