from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from vane import hardware as hw


class HardwareTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.put("class/dmi/id/sys_vendor", "Acer")
        self.put("class/dmi/id/product_name", "Predator PHN16-71")
        self.put("class/power_supply/ACAD/type", "Mains")
        self.put("class/power_supply/ACAD/online", "1")
        self.put("firmware/acpi/platform_profile", "balanced")
        self.put("firmware/acpi/platform_profile_choices",
                 "low-power quiet balanced balanced-performance performance")
        self.put("class/hwmon/hwmon42/name", "acer")
        self.put("class/hwmon/hwmon42/fan1_input", "1732")
        self.put("class/hwmon/hwmon42/fan2_input", "0")
        self.put("class/hwmon/hwmon42/temp1_input", "51000")
        self.put("class/hwmon/hwmon42/temp2_input", "0")

    def put(self, key, value):
        path = self.root / key
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(value + "\n")

    def state(self):
        return hw.inspect_system(self.root)

    def test_acer_mapping(self):
        state = self.state()
        self.assertEqual(state.model, "Acer Predator PHN16-71")
        self.assertEqual(state.selected, "Balanced")
        self.assertEqual(state.modes, dict(Quiet="quiet", Balanced="balanced",
                                           Performance="balanced-performance"))
        self.assertTrue(state.ac)
        self.put("firmware/acpi/platform_profile", "performance")
        self.assertIsNone(self.state().selected)
        self.put("firmware/acpi/platform_profile_choices", "quiet balanced performance")
        self.assertNotIn("Performance", self.state().modes)

    def test_battery_and_unknown_profile(self):
        self.put("class/power_supply/ACAD/online", "0")
        state = self.state()
        self.assertFalse(state.blocked("Balanced"))
        for mode in ("Quiet", "Performance", "Turbo"):
            self.assertTrue(state.blocked(mode))
            with patch.object(hw, "inspect_system", return_value=state), \
                 patch("subprocess.run") as run, self.assertRaises(RuntimeError):
                hw.switch_mode(mode)
            run.assert_not_called()

    def test_confirmed_mode_write(self):
        state = self.state()
        after = replace(state, current="balanced-performance")
        with patch.object(hw, "inspect_system", side_effect=[state, after]), \
             patch("os.access", return_value=False), patch.object(Path, "exists", return_value=True), \
             patch("subprocess.run") as run:
            run.return_value.returncode = 0
            hw.switch_mode("Performance")
        self.assertEqual(run.call_args.args[0], ["/usr/bin/pkexec", "/usr/bin/tee", str(hw.PROFILE)])
        self.assertEqual(run.call_args.kwargs["input"], "balanced-performance\n")

    def test_refused_or_unconfirmed_mode(self):
        with patch.object(hw, "inspect_system", return_value=self.state()), \
             patch("os.access", return_value=True), patch("subprocess.run") as run:
            run.return_value.returncode = 126
            with self.assertRaisesRegex(RuntimeError, "cancelled"):
                hw.switch_mode("Quiet")
            run.return_value.returncode = 0
            with self.assertRaisesRegex(RuntimeError, "confirm"):
                hw.switch_mode("Quiet")

    def test_both_linuwu_controllers_and_fan_order(self):
        for path in reversed(hw.FAN_FILES):
            self.put(path.relative_to(hw.SYS), "40,65")
            state = self.state()
            self.assertEqual(state.applied, (40, 65))
            self.assertEqual(state.controller, path)
            self.assertEqual(state.fans, (hw.Fan("CPU fan", 1732, 0, 51),
                                          hw.Fan("GPU fan", 0, 1, None)))
            self.assertEqual(hw.fan_command(path, (0, 100)), f"echo 0,100 | sudo tee {path}")

    def test_missing_sensor_and_bad_data(self):
        self.put(hw.FAN_FILES[0].relative_to(hw.SYS), "101,20")
        self.put("class/hwmon/hwmon42/fan2_input", "n/a")
        (self.root / "class/hwmon/hwmon42/fan1_input").unlink()
        state = self.state()
        self.assertIsNone(state.applied)
        self.assertEqual([fan.rpm for fan in state.fans], [None, None])
        self.assertEqual([fan.channel for fan in state.fans], [0, 1])

    def test_other_linux_machine(self):
        self.put("class/dmi/id/sys_vendor", "Vendor")
        self.put("class/dmi/id/product_name", "Model")
        self.put("class/hwmon/hwmon42/name", "other")
        self.put("class/hwmon/hwmon42/fan3_input", "1900")
        self.put("class/hwmon/hwmon42/fan3_label", "Rear")
        self.put("firmware/acpi/platform_profile_choices", "low-power balanced performance")
        state = self.state()
        self.assertFalse(state.acer)
        self.assertEqual(state.modes["Quiet"], "low-power")
        self.assertEqual(state.modes["Performance"], "performance")
        self.assertEqual(len(state.fans), 3)
        self.assertEqual(state.fans[2], hw.Fan("Rear", 1900))
        self.assertIsNone(state.controller)
        for fan in state.fans:
            self.assertIsNone(fan.channel)

    def test_profile_daemon(self):
        with patch("shutil.which", return_value="/usr/bin/powerprofilesctl"), \
             patch("subprocess.run") as run:
            run.return_value.stdout = "  performance:\n    Driver: test\n* balanced:\n  power-saver:\n"
            modes, current = hw.daemon_profiles()
        self.assertEqual(current, "balanced")
        self.assertEqual(modes["Quiet"], "power-saver")

    def test_blank_system(self):
        with TemporaryDirectory() as root:
            state = hw.inspect_system(Path(root))
            self.assertEqual(state.modes, {})
            self.assertIsNone(state.ac)
            self.assertFalse(state.fans)
            self.assertIsNone(state.controller)

    def test_command_validation_and_presets(self):
        for value in hw.PRESETS.values():
            self.assertEqual(hw.parse_pair(f"{value},{value}"), (value, value))
        for values in ((1,), (0, 0, 0), (-1, 55), (55, 101), ("2", 8), (True, 3), (0, 1.2)):
            with self.assertRaises(ValueError):
                hw.fan_command(hw.FAN_FILES[0], values)
        with self.assertRaises(ValueError):
            hw.fan_command(Path("/tmp/unknown"), (0, 0))
        self.assertIsNone(hw.parse_pair("4,8; echo bad"))
