"""No hardware access. Use synthetic platform, ACPI and class symlinks."""
from pathlib import Path
from tempfile import TemporaryDirectory
import inspect
import unittest
from unittest.mock import Mock

from helper import control
from vane.backends import limits
from vane.hardware import read


class ControlTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.platform = self.root / "devices/platform"
        self.drivers = self.root / "bus/platform/drivers"
        self.vendor = self.root / "class/dmi/id/sys_vendor"
        self.bat = self.root / "devices/LNXSYSTM:00/PNP0C0A:00/power_supply/BAT0"
        self.mode = self.bat / "charge_types"
        self.start = self.bat / "charge_control_start_threshold"
        self.end = self.bat / "charge_control_end_threshold"

    def put(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(data))

    def link(self, path, target):
        path.parent.mkdir(parents=True, exist_ok=True)
        target.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)

    def setup_device(self, name, driver, module):
        d = self.platform / name
        self.link(d / "driver", self.drivers / driver)
        self.link(self.drivers / driver / "module", self.root / "module" / module)
        self.put(self.root / "module" / module / "initstate", "live")
        return d

    def battery(self, kind):
        self.put(self.vendor, "Dell Inc." if kind == "dell" else "LENOVO")
        self.link(self.root / "class/power_supply/BAT0", self.bat)
        self.link(self.bat / "device", self.bat.parent.parent)
        self.link(self.bat.parent.parent / "physical_node/driver", self.drivers / "acpi-battery")
        self.put(self.bat / "type", "Battery")
        self.put(self.bat / "present", 1)
        if kind == "idea":
            self.setup_device("VPC2004:00", "ideapad_acpi", "ideapad_laptop")
            self.put(self.mode, "[Standard] Fast Long_Life")
            return
        if kind == "dell":
            self.setup_device("dell-laptop", "dell-laptop", "dell_laptop")
            self.put(self.mode, "[Custom] Adaptive Standard Trickle Fast")
        else:
            self.setup_device("thinkpad_acpi", "thinkpad_acpi", "thinkpad_acpi")
        self.put(self.start, 60)
        self.put(self.end, 80)

    def controls(self):
        return {c.op: c for c in limits.discover(self.root, read)}

    def deny(self, request):
        writer = Mock()
        with self.assertRaises(control.Denied):
            control.apply(request, self.root, writer)
        writer.assert_not_called()

    def apply(self, request):
        def writer(path, value):
            self.assertTrue(path.resolve().is_relative_to(self.root))
            if path == self.mode:
                old = path.read_text().replace("[", "").replace("]", "")
                value = old.replace(value, f"[{value}]")
            self.put(path, value)

        self.assertEqual(control.apply(request, self.root, writer), "confirmed")

    def test_contract(self):
        self.assertEqual(control.LIMIT_OPS, limits.LIMIT_OPS)
        for name in ("_controls", "_light", "_bound", "_plain", "_modes", "_level", "_charge"):
            self.assertEqual(inspect.getsource(getattr(control, name)),
                             inspect.getsource(getattr(limits, name)))

    def test_threshold_validation_at_write(self):
        self.battery("think")
        first, end = self.controls().values()
        self.assertEqual(first.choices, tuple(range(80)))
        self.assertEqual(end.choices, tuple(range(61, 101)))
        req = end.request(75)
        for value in (60, 10, True, "75", 75.0, "60;command", 101, -1):
            self.deny(req | {"value": value})
        self.deny(req | {"index": False})
        self.deny(req | {"path": "../BAT1"})
        self.apply(req)
        self.deny(req)
        self.assertEqual(self.controls()["start"].choices[-1], 74)
        self.put(self.root / "class/power_supply/BAT1/type", "Battery")
        self.assertFalse(self.controls())
        self.deny(first.request(50))

    def test_dell_gap_and_mode_dependency(self):
        self.battery("dell")
        caps = self.controls()
        self.assertEqual(caps["start"].choices, tuple(range(50, 76)))
        self.assertEqual(caps["end"].choices, tuple(range(65, 101)))
        self.deny(caps["start"].request(75) | {"value": 76})
        self.apply(caps["charge_type"].request("Standard"))
        self.assertEqual(set(self.controls()), {"charge_type"})
        self.deny(caps["end"].request(90))

    def test_ideapad_uses_enumerated_modes_only(self):
        self.battery("idea")
        cap = self.controls()["conservation"]
        self.assertEqual(cap.choices, ("Standard", "Long_Life"))
        self.apply(cap.request("Long_Life"))
        req = self.controls()["conservation"].request("Standard")
        for invalid in ("Fast", "Long Life", "0", "Trickle"):
            self.deny(req | {"value": invalid})
        for raw in ("Standard", "[Standard] [Long_Life]", "[Long_Life] Unknown", "[Standard] Fast"):
            self.put(self.mode, raw)
            self.assertFalse(self.controls())
            self.deny(req)

    def test_refuse_links_stale_drivers_or_unknown_quirks(self):
        self.battery("think")
        req = self.controls()["start"].request(68)
        status = self.root / "module/thinkpad_acpi/initstate"
        self.put(status, "going")
        self.deny(req)
        self.put(status, "live")
        self.put(self.vendor, "Acer")
        self.deny(req)
        self.put(self.vendor, "LENOVO")
        self.start.unlink()
        self.start.symlink_to(self.end)
        self.deny(req)

    def test_report_driver_rounding(self):
        self.battery("think")
        req = self.controls()["end"].request(82)
        with self.assertRaisesRegex(control.Denied, "reports 85"):
            control.apply(req, self.root, lambda path, value: self.put(path, 85))

    def test_keyboard_bounds_and_trigger(self):
        d = self.setup_device("kbd", "platform_leds", "platform_leds")
        light = d / "leds/demo::kbd_backlight"
        self.link(self.root / "class/leds" / light.name, light)
        self.link(light / "device", d)
        self.put(light / "trigger", "[none] timer")
        self.put(light / "brightness", 2)
        self.put(light / "max_brightness", 3)
        cap = self.controls()["brightness"]
        self.assertEqual(cap.choices, (0, 1, 2, 3))
        with self.assertRaises(ValueError):
            cap.request(True)
        self.deny(cap.request(0) | {"value": 4})
        self.apply(cap.request(0))
        req = self.controls()["brightness"].request(2)
        self.put(light / "trigger", "none [timer]")
        self.deny(req)
        self.put(light / "trigger", "[none]")
        self.link(self.root / "class/leds/other::kbd_backlight", light)
        self.deny(req)
