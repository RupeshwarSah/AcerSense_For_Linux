import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from helper import control
from vane.backends import acer
from vane.hardware import inspect_system
from vane.keyboard import read_keyboard

if __package__:
    from . import acer_fixture as fixture
else:
    import acer_fixture as fixture


class Providers(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        fixture.attach(self.root)
        self.device = self.root / fixture.DEVICE
        self.model = self.root / "class/dmi/id/product_name"
        self.mod = self.root / fixture.MODULE
        (self.device / "predator_sense/fan_speed").write_text("0,100")

    def test_contract(self):
        db = json.loads((Path(__file__).resolve().parents[1] / "docs/compatibility.json").read_text())
        self.assertEqual(acer.GROUPS, {m: g for g, models in control.ACER_MODELS.items() for m in models})
        self.assertEqual(acer.DEFAULTS, control.LINUWU_DEFAULTS)
        self.assertEqual(acer.REVIEWED, control.LINUWU_REVISION)
        for name, group in acer.GROUPS.items():
            row = next(row for row in db["targets"] if name in row["models"])
            self.assertIn(group, row["interfaces"])
            fixture.set_family(self.root, nitro=group.startswith("nitro"))
            self.model.write_text(name)
            self.assertEqual(control.acer_group(self.root), group)
            self.assertTrue(inspect_system(self.root).report.permits("fan"))

    def blocked(self):
        state = inspect_system(self.root)
        self.assertIsNone(state.controller)
        self.assertFalse(state.report.permits("fan"))
        self.assertIsNone(control.acer_group(self.root))
        self.assertFalse(read_keyboard(self.root).supported)
        self.assertTrue(state.report.issues)

    def test_no_inference_from_brand(self):
        for invalid in ("Predator PH315-52", "Predator PH315-53", "Nitro AN515-54", "Predator", ""):
            self.model.write_text(invalid)
            self.blocked()

    def test_evidence_disappears(self):
        for field in ("initstate", "parameters/force_caps", "srcversion"):
            path = self.mod / field
            original = path.read_text()
            path.write_text("unknown")
            self.blocked()
            path.write_text(original)
        (self.device / "nitro_sense").mkdir()
        self.blocked()

    def test_sensor_independent_of_control(self):
        chip = self.root / "class/hwmon/hwmon91"
        chip.mkdir(parents=True)
        (chip / "fan3_input").write_text("3100")
        (self.device / "driver/module").unlink()
        self.blocked()
        state = inspect_system(self.root)
        self.assertEqual(state.fans[0].rpm, 3100)
        self.assertEqual(state.report.capabilities["rpm"].access, "monitor")

    def test_legacy_rejections(self):
        from unittest.mock import patch, Mock
        from vane import session, hardware
        from vane.backends.registry import Report
        report = Report("Acer", "Predator PHN16-71", "", "", "", "", "predator_sense")
        for key in ("fan", "battery", "profile", "timeout", "zones", "effect"):
            report.add(key, "fixture", "control")
        (self.device / "predator_sense/backlight_timeout").write_text("0")
        with patch.object(hardware, "SYS", self.root), patch.object(hardware, "inspect_system",
                                                                  return_value=Mock(report=report)):
            self.assertTrue(session.legacy_ready({"op": "fan"}))
            self.assertFalse(session.legacy_ready({"op": "led"}))
            self.model.write_text("Predator PHN16-72")
            self.assertFalse(session.legacy_ready())
            self.model.write_text("Predator PHN16-71")
            (self.mod / "srcversion").write_text("changed")
            self.assertFalse(session.legacy_ready())
        child = Mock()
        client = session.Session(Mock())
        client.child, client.generation, client.unlocked = child, "legacy", True
        with patch.object(session, "installation", return_value=None):
            client.request({"op": "fan"}, Mock())
        child.stdin.write.assert_not_called()
        self.assertFalse(client.unlocked)
