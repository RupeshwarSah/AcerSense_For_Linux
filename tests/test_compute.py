"""Synthetic hotplug, hybrid graphics, battery enumeration and CPU counters."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from vane.monitor import Monitor


class ComputeTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.monitor = Monitor(self.root, self.root / "proc")

    def put(self, prefix, **files):
        path = self.root / prefix
        path.mkdir(parents=True, exist_ok=True)
        for name, value in files.items():
            (path / name).write_text(str(value) + "\n")
        return path

    def sample(self):
        return self.monitor.sample(SimpleNamespace(fans=()))

    def test_memory_topology_thread_averages_and_counter_resets(self):
        self.put("proc", stat="cpu0 100 0 0 100\ncpu1 100 0 0 100",
                 meminfo="MemTotal: 1024000 kB\nMemAvailable: 256000 kB")
        for i in (0, 1):
            path = f"devices/system/cpu/cpu{i}/"
            self.put(path + "topology", physical_package_id=0, core_id=2)
            self.put(path + "thermal_throttle", package_throttle_count=7)
        self.sample()
        self.put("proc", stat="cpu0 200 0 0 100\ncpu1 100 0 0 200")
        point = self.sample()
        self.assertIn("1 physical core", point.details[0])
        self.assertIn("50%", point.details[1])
        self.assertIn("7 peak counter", point.details[2])
        self.assertEqual(point.metrics["memory_usage"], 75)
        self.put("proc", stat="cpu0 0 0 0 0", meminfo="MemAvailable: 305 kB\nMemTotal: 10 kB")
        point = self.sample()
        self.assertNotIn("memory_usage", point.metrics)
        self.assertNotIn("Package.core", str(point.details))

    def test_tctl_is_not_die_or_package_and_thermal_fallback_is_scoped(self):
        self.put("class/hwmon/hwmon6", name="k10temp", temp1_label="Tctl", temp1_input=62000)
        self.put("class/thermal/thermal_zone0", type="acpitz", temp=73000)
        point = self.sample()
        self.assertIsNone(point.cpu_temp)
        self.assertEqual(point.metrics["Tctl"], 62)
        self.put("class/thermal/thermal_zone3", type="x86_pkg_temp", temp=55000)
        self.assertEqual(self.sample().cpu_temp, 55)
        self.put("class/hwmon/hwmon6", temp2_label="Tdie", temp2_input=50000)
        self.assertEqual(self.sample().cpu_temp, 50)

    def test_package_energy_rate_invalid_decreasing_or_inaccessible(self):
        sample = self.monitor.compute.power
        path = "class/powercap/intel-rapl:0"
        self.put(path, name="package-0", energy_uj=1000000000)
        self.assertIsNone(sample(1))
        self.put(path, energy_uj=1045000000)
        self.assertEqual(sample(3), 22.5)
        for value in ("3", "unavailable", "0"):
            self.put(path, energy_uj=value)
            self.assertIsNone(sample(4))
        self.monitor.compute.reset()
        self.assertIsNone(sample(5))

    def test_hybrid_metrics_skip_sleeping_gpu(self):
        for i, (driver, vendor) in enumerate((("nvidia", "10de"), ("i915", "8086"), ("amdgpu", "1002"))):
            device = self.put(f"bus/pci/devices/0000:0{i}:00.0",
                              vendor="0x" + vendor, **{"class": "0x030000"})
            (device / "driver").symlink_to(self.put("drivers/" + driver))
            self.put(device / "power", runtime_status="active" if i else "suspended", runtime_usage=1)
            if driver == "i915":
                self.put(device / "drm/card7/gt/gt0", rps_act_freq_mhz=540)
            if driver == "amdgpu":
                self.put(device, gpu_busy_percent=90, mem_info_vram_total=8589934592)
                self.put(device / "hwmon/hwmon8", name="amdgpu", freq1_input=2100000000,
                         power1_average=55000000, temp1_input=67000)
        with patch("vane.monitor.subprocess.run") as smi:
            point = self.sample()
            smi.assert_not_called()
        self.assertEqual(point.gpu_state, "Inactive")
        self.assertEqual(point.metrics["gpu2_usage"], 90)
        self.assertEqual(point.metrics["gpu2_total"], 8192)
        self.assertEqual(point.metrics["gpu2_power"], 55)
        self.assertEqual(point.metrics["gpu2_mhz"], 2100)
        self.assertEqual(point.metrics["gpu3_mhz"], 540)

    def test_removable_system_packs(self):
        for i in range(4):
            self.put(f"class/power_supply/BAT{i}", type="Battery", capacity=40 + i,
                     present=int(i != 1), scope="Device" if i == 2 else "System")
        point = self.sample()
        self.assertEqual(point.battery, point.batteries[0])
        self.assertEqual([b.percent for b in point.batteries], [40, 43])
        self.put("class/power_supply/BAT0", present=0)
        self.assertEqual(self.sample().battery.percent, 43)
