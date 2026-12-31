from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from vane.backends import asus



def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ""


class AsusTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dev = self.root / "devices/platform/asus-nb-wmi"
        self.driver = self.root / "bus/platform/drivers/asus-nb-wmi"
        self.mod = self.root / "module/asus_nb_wmi"
        for path in (self.dev, self.driver, self.mod):
            path.mkdir(parents=True)

    def probe(self, name="ROG Zephyrus"):
        return asus.probe(self.root, read, "ASUSTeK COMPUTER INC.", name)

    def test_vendor_and_missing_binding(self):
        self.assertIsNone(asus.probe(self.root, read, "ASUS-like", "ROG"))
        for name in ("VivoBook", "Zenbook", "TUF Gaming", "Unknown"):
            self.assertEqual(self.probe(name)["drivers"], ())
        (self.dev / "driver").symlink_to(self.mod)
        self.assertEqual(self.probe()["drivers"], ())

    def test_binding_revision_and_features(self):
        (self.dev / "driver").symlink_to(self.driver)
        (self.driver / "module").symlink_to(self.mod)
        led = self.root / "class/leds/asus::kbd_backlight"
        led.mkdir(parents=True)
        (led / "device").symlink_to(self.dev)
        (led / "brightness").write_text("1")
        chip = self.dev / "hwmon/hwmon27"
        chip.mkdir(parents=True)
        (chip / "fan1_input").write_text("2200")
        for revision in ("1.0", "5EABCD123"):
            (self.mod / "srcversion").write_text(revision)
            info = self.probe()
            self.assertEqual(info["family"], "ASUS Zephyrus")
            self.assertEqual(info["drivers"], ("asus-nb-wmi",))
            for item in ("keyboard LED", "tachometers", revision):
                self.assertIn(item, " ".join(info["notes"]))
            self.assertFalse(info["block"])

    def test_cached_limit_is_never_authority(self):
        pack = self.root / "class/power_supply/BAT1"
        pack.mkdir(parents=True)
        (pack / "type").write_text("Battery")
        path = pack / "charge_control_end_threshold"
        path.write_text("80")
        self.assertIn("80%", " ".join(self.probe()["notes"]))
        path.write_text("999")
        self.assertIn("end", self.probe()["block"])
        self.assertNotIn("999", " ".join(self.probe()["notes"]))
