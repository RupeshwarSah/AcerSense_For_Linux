from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
from gi.repository import Gio, GLib
from helper import control
from vane import hardware, session
from vane.backends import power

if __package__:
    from . import acer_fixture
else:
    import acer_fixture


class Vendors(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def put(self, name, value):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(value)

    def test_restricted_profiles_both_routes(self):
        self.put("firmware/acpi/platform_profile_choices", "performance")
        for vendor, model in (("Dell Inc.", "Alienware x16"), ("HP", "OMEN 15")):
            self.put("class/dmi/id/sys_vendor", vendor)
            self.put("class/dmi/id/product_name", model)
            with patch.object(control, "SYS", self.root):
                self.assertFalse(hardware.inspect_system(self.root).modes)
                with self.assertRaises(control.Denied):
                    control.destination(self.root, "profile", "Performance")
                with self.assertRaises(control.Denied):
                    control.Desktop.__new__(control.Desktop).dispatch(
                        {"op": "service_profile", "mode": "Performance"})

    def test_framework_sensor_binding(self):
        self.put("class/dmi/id/sys_vendor", "Framework")
        self.put("class/hwmon/hwmon2/name", "cros_ec")
        self.put("class/hwmon/hwmon2/fan1_input", "2240")
        driver = self.root / "bus/platform/drivers/cros-ec-hwmon"
        driver.mkdir(parents=True)
        device = self.root / "class/hwmon/hwmon2/device"
        device.mkdir()
        (device / "driver").symlink_to(driver)
        state = hardware.inspect_system(self.root)
        self.assertIn("cros-ec-hwmon", state.report.drivers)
        self.assertEqual(state.fans[0].rpm, 2240)
        self.assertIsNone(state.controller)

    def test_conflicts_per_operation(self):
        acer_fixture.attach(self.root)
        self.put(acer_fixture.DEVICE / "predator_sense/fan_speed", "0,0")
        self.put(acer_fixture.DEVICE / "predator_sense/battery_limiter", "0")
        state = hardware.inspect_system(self.root, power.Managers(("fancontrol.service",)))
        self.assertIsNone(state.controller)
        self.assertIsNotNone(state.limiter)
        for op, unit in (("fan", "fancontrol.service"), ("zones", "openrgb.service")):
            d = control.Desktop.__new__(control.Desktop)
            d.gio, d.glib, d.bus = Gio, GLib, Mock()
            d.bus.call_sync.side_effect = [Mock(unpack=lambda: (["org.freedesktop.systemd1"],)),
                                           Mock(unpack=lambda: ([(unit,)],))]
            with self.assertRaises(control.Denied):
                d.manager({"op": op})

    def test_legacy_battery_rechecks_services(self):
        with patch("vane.backends.acer.local_v1_compatible", return_value=True), patch(
                "vane.backends.power.discover", return_value=power.Managers(
                    ("tlp.service",), "Conflict")) as check:
            self.assertFalse(session.legacy_ready({"op": "battery", "enabled": False}))
            check.assert_called_once()
