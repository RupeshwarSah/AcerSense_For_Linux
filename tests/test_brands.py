import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from vane.backends import dell, hp, msi
from vane.hardware import read


class Brands(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def bind(self, driver, bus="platform"):
        base = self.root / "bus" / bus / "drivers" / driver
        base.mkdir(parents=True)
        dev = self.root / "devices/platform" / (driver + ".0")
        dev.mkdir(parents=True)
        (base / dev.name).symlink_to(dev)
        (dev / "driver").symlink_to(base)
        return dev

    def test_no_brand_grant(self):
        for mod, name in ((dell, "Dell Inc."), (hp, "HP"), (msi, "MSI")):
            self.assertIsNone(mod.probe(self.root, read, "Other", name))
            self.assertFalse(mod.probe(self.root, read, name, "Unknown")["drivers"])

    def test_dell_binding_drift(self):
        dev = self.bind("dell-laptop")
        state = dell.probe(self.root, read, "Dell Inc.", "Precision")
        self.assertEqual(state["drivers"], ("dell-laptop",))
        self.assertFalse(state["block"])
        (dev / "driver").unlink()
        self.assertFalse(dell.probe(self.root, read, "Dell Inc.", "XPS")["drivers"])

    def test_thermal_aliases(self):
        for mod, vendor, name in [(hp, "HP", "OMEN"), (dell, "Dell Inc.", "Alienware")]:
            self.assertEqual(mod.probe(self.root, read, vendor, name)["block"],
                             ("profile", "service_profile"))
        self.bind("hp-wmi")
        self.assertIn("profile", hp.probe(self.root, read, "Hewlett-Packard", "Victus")["block"])
        self.bind("alienware-wmi-wmax", "wmi")
        self.assertIn("service_profile", dell.probe(self.root, read, "Dell Inc.", "G15")["block"])

    def test_msi_inputs_optional(self):
        self.bind("msi-wmi-platform", "wmi")
        vendor = "Micro-Star International Co., Ltd."
        state = msi.probe(self.root, read, vendor, "Modern")
        self.assertIn("msi-wmi-platform", state["drivers"])
        self.assertIn("without visible", state["notes"][-1])
        sensor = self.root / "class/hwmon/hwmon45"
        sensor.mkdir(parents=True)
        (sensor / "name").write_text("msi_wmi_platform")
        (sensor / "fan3_input").write_text("2550")
        self.assertIn("detected", msi.probe(self.root, read, vendor, "Modern")["notes"][-1])
