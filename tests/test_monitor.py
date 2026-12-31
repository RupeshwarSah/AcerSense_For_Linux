"""Monitoring tests use fake Linux files and never execute a GPU utility."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from vane.hardware import Fan
from vane.monitor import History, Monitor, Snapshot, battery_info


class MonitoringTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.monitor = Monitor(self.root, self.root / "proc")
        self.state = SimpleNamespace(fans=())
        command = patch("vane.monitor.subprocess.run")
        self.smi = command.start()
        self.addCleanup(command.stop)

    def put(self, path, value):
        f = self.root / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f"{value}\n")

    def battery(self, **values):
        for key, value in dict(type="Battery", **values).items():
            self.put("class/power_supply/BAT0/" + key, value)
        return battery_info(self.root)

    def gpu(self, state, address="0000:01:00.0", **power):
        pci = "bus/pci/devices/" + address + "/"
        self.put(pci + "vendor", "0x10de")
        self.put(pci + "class", "0x030000")
        self.put(pci + "device", "0x28e1")
        self.put(pci + "power/runtime_status", state)
        for key, value in power.items():
            self.put(pci + "power/" + key, value)

    def sample(self):
        return self.monitor.sample(self.state)

    def test_unavailable(self):
        sample = self.sample()
        self.assertIsNone(sample.cpu_temp)
        self.assertIsNone(sample.cpu_usage)
        self.assertIsNone(sample.cpu_mhz)
        self.assertEqual(sample.cores, ())
        self.assertEqual(sample.gpu_state, "Unavailable")
        self.assertIsNone(sample.battery)
        self.smi.assert_not_called()

    def test_cpu_package_and_core_order(self):
        self.put("proc/cpuinfo", "model name : Demo CPU")
        chip = "class/hwmon/hwmon12/"
        self.put(chip + "name", "coretemp")
        for index, label in enumerate(("Package id 0", "Core 12", "Core 4"), 1):
            self.put(chip + f"temp{index}_label", label)
            self.put(chip + f"temp{index}_input", 45000 + index * 1000)
        first = self.sample()
        self.assertEqual(first.cpu_model, "Demo CPU")
        self.assertEqual(first.cpu_temp, 46)
        self.assertEqual(first.cores, (("Core 4", 48), ("Core 12", 47)))
        self.put(chip + "temp1_input", 55000)
        self.sample()
        self.put(chip + "temp1_input", "not a temperature")
        latest = self.sample()
        self.assertIsNone(latest.cpu_temp)
        self.assertEqual((latest.cpu_min, latest.cpu_max), (46, 55))

    def test_cpu_usage_with_iowait_and_guest_fields(self):
        base = "devices/system/cpu/cpufreq"
        for i, khz in enumerate((800000, 2200000)):
            self.put(base + f"/policy{i}/scaling_cur_freq", khz)
        self.put("proc/stat", "cpu  100 0 0 900 0 0 0 0 0 0")
        self.assertIsNone(self.sample().cpu_usage)
        self.put("proc/stat", "cpu  125 0 0 970 5 0 0 0 25 0")
        sample = self.sample()
        self.assertEqual(sample.cpu_usage, 25)
        self.assertEqual(sample.cpu_mhz, 1500)
        self.assertIsNone(self.sample().cpu_usage)

    def test_resume_gap_and_fan_peaks(self):
        self.state.fans = (Fan("GPU", 1801, 1), Fan("CPU", 1602, 0))
        self.put("proc/stat", "cpu 100 0 0 900")
        self.sample()
        self.monitor.resume()
        self.state.fans = (Fan("CPU", 1300, 0), Fan("GPU", 0, 1))
        self.put("proc/stat", "cpu 250 0 0 950")
        point = self.sample()
        self.assertIsNone(point.cpu_usage)
        self.assertEqual(point.fan_peak, (1602, 1801))
        self.assertEqual(point.fan_rpm, (1300, 0))
        history = self.monitor.history
        self.assertEqual([v for _, v in history.series("cpu_rpm", 60)], [1602, None, 1300])
        self.assertEqual([v for _, v in history.series("gpu_rpm", 60)], [1801, None, 0])

    def test_bounded_time_ranges(self):
        history = History()
        for n in range(2000):
            history.append(Snapshot(at=n, cpu_usage=n % 100))
            history.append(Snapshot(at=n + 0.1, cpu_usage=n % 100))
        for duration in (60, 300, 900):
            points = history.series("cpu_usage", duration)
            self.assertLessEqual(len(points), duration + 1)
            self.assertGreaterEqual(len(points), duration)
            self.assertEqual(points[-1], (0, 99))
        history.append(Snapshot(at=5000, cpu_usage=44))
        self.assertEqual(history.series("cpu_usage", 900), ((0, 44),))

    def test_sleeping_gpu_or_pending_autosuspend(self):
        for status in ("suspended", "suspending", "resuming", "unknown", "active"):
            self.gpu(status, control="auto", runtime_usage=0)
            point = self.sample()
            self.assertIsNone(point.gpu_usage)
            self.assertIsNone(point.gpu_temp)
            if status == "suspended":
                self.assertEqual(point.gpu_state, "Inactive")
        self.gpu("active", control="auto", runtime_usage="unavailable")
        self.assertIsNone(self.sample().gpu_temp)
        self.smi.assert_not_called()

    def test_second_suspended_gpu_blocks_global_nvml_init(self):
        self.gpu("active", control="auto", runtime_usage=2)
        self.gpu("suspended", address="0000:02:00.0")
        self.assertIsNone(self.sample().gpu_power)
        self.smi.assert_not_called()

    def test_active_gpu_units_and_invalid_values(self):
        self.gpu("active", control="auto", runtime_usage=1)
        self.smi.return_value.stdout = "Demo GPU, 52, 31, 2048, 6144, 18.13"
        point = self.sample()
        self.assertEqual(point.gpu_state, "Active")
        self.assertEqual((point.gpu_model, point.gpu_temp, point.gpu_usage), ("Demo GPU", 52, 31))
        self.assertEqual((point.gpu_used, point.gpu_total, point.gpu_power), (2048, 6144, 18.13))
        self.assertIn("0000:01:00.0", self.smi.call_args.args[0])
        self.smi.return_value.stdout = "Demo GPU, N/A, 101, nan, -1, [Not Supported]"
        point = self.sample()
        self.assertTrue(all(v is None for v in (point.gpu_temp, point.gpu_usage, point.gpu_used,
                                                point.gpu_total, point.gpu_power)))
        self.smi.side_effect = FileNotFoundError()
        self.assertIsNone(self.sample().gpu_temp)

    def test_charge_health_and_power(self):
        pack = self.battery(status="Charging", charge_now=3352000, charge_full=4212000,
                            charge_full_design=5884000, capacity=80, voltage_now=16000000,
                            current_now=500000, cycle_count=78)
        self.assertEqual((pack.now, pack.full, pack.design, pack.unit), (3352, 4212, 5884, "mAh"))
        self.assertEqual(pack.cycles, 78)
        self.assertEqual(pack.percent, 80)
        self.assertAlmostEqual(pack.health, 100 * 4212 / 5884)
        self.assertEqual(pack.watts, 8)
        self.assertIsNone(pack.minutes)
        self.assertEqual(self.battery(time_to_full_now=7200).minutes, 120)

    def test_energy_health_and_average_time(self):
        pack = self.battery(status="Discharging", energy_now=18000000, energy_full=36000000,
                            energy_full_design=45000000, power_now=-13250000, power_avg=12000000)
        self.assertEqual((pack.unit, pack.health, pack.watts), ("Wh", 80, 13.25))
        self.assertEqual((pack.percent, pack.minutes), (50, 90))

    def test_never_mix_charge_and_energy(self):
        pack = self.battery(status="Charging", energy_full=70000000, charge_full_design=4800000,
                            capacity=106, power_now=0)
        self.assertIsNone(pack.health)
        self.assertIsNone(pack.percent)
        self.assertIsNone(pack.minutes)
        self.assertEqual(pack.watts, 0)
        self.assertIsNone(self.battery(energy_full_design=0).health)
        self.assertIsNone(self.battery(scope="Device"))
        self.assertIsNone(self.battery(scope="System", present=0))
