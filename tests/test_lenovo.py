"""Simulated platform devices only."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from vane.backends import lenovo


def read(path):
    return path.read_text().strip() if path.is_file() else ""


class LenovoTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def bind(self, device, driver, module):
        dev = self.root / "devices/platform" / device
        bus = self.root / "bus/platform/drivers" / driver
        mod = self.root / "module" / module
        for folder in (dev, bus, mod):
            folder.mkdir(parents=True, exist_ok=True)
        (dev / "driver").symlink_to(bus)
        (bus / "module").symlink_to(mod)
        (mod / "initstate").write_text("live")
        return mod

    def probe(self, model="Example", vendor="LENOVO"):
        return lenovo.probe(self.root, read, vendor, model)

    def test_name_is_not_capability(self):
        self.assertIsNone(self.probe("ThinkPad", "Other"))
        self.assertEqual(self.probe("Yoga")["drivers"], ())
        (self.root / "module/thinkpad_acpi").mkdir(parents=True)
        self.assertEqual(self.probe("ThinkPad")["drivers"], ())

    def test_bound_and_disappearing(self):
        mod = self.bind("thinkpad_acpi", "thinkpad_acpi", "thinkpad_acpi")
        (mod / "srcversion").write_text("TEST-ONLY")
        self.assertEqual(self.probe()["drivers"], ("thinkpad_acpi",))
        (mod / "initstate").write_text("going")
        self.assertFalse(self.probe()["drivers"])

    def test_ideapad_on_yoga(self):
        version = self.root / "class/dmi/id/product_version"
        version.parent.mkdir(parents=True)
        version.write_text("Yoga example")
        self.bind("VPC2004:00", "ideapad_acpi", "ideapad_laptop")
        self.assertEqual(self.probe()["family"], "Lenovo Yoga")
        self.assertEqual(self.probe()["drivers"], ("ideapad_acpi",))
        self.bind("thinkpad_acpi", "thinkpad_acpi", "thinkpad_acpi")
        self.assertIn("conservation", self.probe()["block"])

    def test_unexpected_driver_and_external_controller(self):
        self.bind("VPC2004:00", "unknown", "ideapad_laptop")
        self.assertEqual(self.probe()["drivers"], ())
        self.bind("legion", "legion", "legion_laptop")
        info = self.probe("Legion")
        self.assertEqual(info["drivers"], ("legion",))
        self.assertEqual(set(info["block"]), {"profile", "brightness"})
