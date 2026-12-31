"""Read-only Linux monitoring. Call sample() from a single worker, never GTK."""

from collections import deque
import csv
from dataclasses import dataclass
from functools import lru_cache
import math
from pathlib import Path
import re
import subprocess
from threading import Event, Lock
import time

from .hardware import SYS, number, read


@dataclass(frozen=True)
class Battery:
    name: str = ""
    status: str = "Unknown"
    percent: int | None = None
    health: float | None = None
    now: float | None = None
    full: float | None = None
    design: float | None = None
    unit: str = ""
    watts: float | None = None
    cycles: int | None = None
    minutes: int | None = None


@dataclass(frozen=True)
class Snapshot:
    at: float = 0
    cpu_model: str = ""
    cpu_temp: float | None = None
    cpu_usage: float | None = None
    cpu_mhz: float | None = None
    cores: tuple[tuple[str, float | None], ...] = ()
    cpu_min: float | None = None
    cpu_max: float | None = None
    gpu_model: str = ""
    gpu_state: str = "Unavailable"
    gpu_temp: float | None = None
    gpu_usage: float | None = None
    gpu_used: float | None = None
    gpu_total: float | None = None
    gpu_power: float | None = None
    fan_rpm: tuple[int | None, ...] = ()
    fan_peak: tuple[int | None, ...] = ()
    battery: Battery | None = None


class History:
    """Store at most two points per second, with explicit collection gaps."""

    KEYS = ("cpu_temp", "gpu_temp", "cpu_usage", "gpu_usage", "cpu_rpm", "gpu_rpm")
    SECONDS = 900

    def __init__(self):
        self._points = deque(maxlen=2 * self.SECONDS + 2)
        self._lock = Lock()

    def append(self, sample, cpu_rpm=None, gpu_rpm=None, gap=False):
        values = (sample.cpu_temp, sample.gpu_temp, sample.cpu_usage, sample.gpu_usage,
                  cpu_rpm, gpu_rpm)
        at = sample.at
        with self._lock:
            while self._points and self._points[0][0] < at - self.SECONDS:
                self._points.popleft()
            if self._points:
                last = self._points[-1][0]
                if gap:
                    self._points.append(((last + at) / 2, (None,) * len(values)))
                elif int(last) == int(at):
                    # Refresh clicks should not displace the full 15-minute window.
                    self._points.pop()
            self._points.append((at, values))

    def series(self, key, seconds):
        """Return (seconds before latest sample, value) in chronological order."""
        index = self.KEYS.index(key)
        with self._lock:
            if not self._points:
                return ()
            latest = self._points[-1][0]
            return tuple((latest - at, values[index]) for at, values in self._points
                         if latest - at <= seconds)


def _magnitude(path):
    value = read(path)
    return abs(int(value)) if re.fullmatch(r"-?[0-9]{1,10}", value) else None


def _remaining(bat, status, kind, now, full):
    # Avoid extrapolating hours from a single noisy instantaneous sample.
    if status not in ("Charging", "Discharging"):
        return None
    charging = status == "Charging"
    target = "full" if charging else "empty"
    for suffix in ("avg", "now"):
        seconds = number(bat / f"time_to_{target}_{suffix}")
        if seconds:
            return round(seconds / 60)
    rate = _magnitude(bat / ("power_avg" if kind == "energy" else "current_avg"))
    if rate and now is not None and (not charging or full):
        remaining = (full - now) if charging else now
        if remaining > 0:
            return round(60 * remaining / rate)
    return None


def battery_info(root=SYS):
    """Report the first present system battery, excluding peripheral batteries."""
    supplies = root / "class/power_supply"
    bat = next((p for p in sorted(supplies.glob("*"))
                if read(p / "type") == "Battery" and read(p / "scope") != "Device"
                and read(p / "present") != "0"), None)
    if not bat:
        return None

    # Select one complete family of measurements. Never divide Wh by Ah.
    def values(kind):
        return (number(bat / f"{kind}_now"), number(bat / f"{kind}_full") or None,
                number(bat / f"{kind}_full_design") or None)

    def quality(group):
        _, full, design = group[1]
        return (bool(full and design), sum(n is not None for n in group[1]))

    kind, (now, full, design) = max(((k, values(k)) for k in ("energy", "charge")),
                                    key=quality)
    unit, divisor = ("Wh", 1_000_000) if kind == "energy" else ("mAh", 1000)
    percent = number(bat / "capacity")
    if percent is None and now is not None and full:
        percent = round(100 * now / full)
    if percent is not None and percent > 100:
        percent = None
    power = _magnitude(bat / "power_now")
    watts = power / 1e6 if power is not None else None
    if watts is None:
        amps = _magnitude(bat / "current_now")
        voltage = number(bat / "voltage_now")
        if amps is not None and voltage:
            watts = amps * voltage / 1e12
    status = read(bat / "status") or "Unknown"
    return Battery(name=read(bat / "model_name") or bat.name, status=status,
                   percent=percent, health=100 * full / design if full and design else None,
                   now=now / divisor if now is not None else None,
                   full=full / divisor if full else None,
                   design=design / divisor if design else None, unit=unit, watts=watts,
                   cycles=number(bat / "cycle_count"),
                   minutes=_remaining(bat, status, kind, now, full))


def _cpu_ticks(proc):
    # Linux includes guest time in user/nice; only sum through steal.
    fields = read(proc / "stat").split("\n", 1)[0].split()
    if len(fields) < 5 or fields[0] != "cpu" or not all(
            x.isdecimal() and len(x) <= 20 for x in fields[1:9]):
        return None
    ticks = list(map(int, fields[1:9]))
    return sum(ticks), sum(ticks[3:5])


def _temperature(path):
    raw = number(path)
    return raw / 1000 if raw and raw < 150000 else None


def _cpu_sensors(root):
    packages, cores = [], []
    for chip in sorted((root / "class/hwmon").glob("hwmon*")):
        if read(chip / "name") not in ("coretemp", "k10temp", "zenpower"):
            continue
        for label in chip.glob("temp*_label"):
            name = read(label)
            value = _temperature(label.with_name(label.name.replace("_label", "_input")))
            if name.startswith("Package id") or name == "Tdie":
                if value is not None:
                    packages.append(value)
            elif re.fullmatch(r"Core [0-9]+", name):
                cores.append((name, value))
    return max(packages, default=None), tuple(sorted(cores, key=lambda c: int(c[0][5:])))


def _frequency(root):
    policies = root / "devices/system/cpu/cpufreq"
    freqs = [khz for f in policies.glob("policy*/scaling_cur_freq")
             if (khz := number(f)) and khz < 20_000_000]
    return sum(freqs) / (1000 * len(freqs)) if freqs else None


@lru_cache(maxsize=16)
def _pci_model(vendor, device):
    # Use a local, static PCI database; even the NVIDIA information procfs
    # entry may touch a suspended device on some driver versions.
    for path in ("/usr/share/hwdata/pci.ids", "/usr/share/misc/pci.ids"):
        try:
            with open(path, encoding="utf-8", errors="replace") as database:
                found = False
                for row in database:
                    if row.startswith(vendor + "  "):
                        found = True
                    elif found and row.startswith("\t" + device + "  "):
                        label = row[5:].strip()
                        return label.partition("[")[2].rstrip("]") or label
                    elif found and row[:1] not in ("\t", "#", "\n"):
                        break
        except OSError:
            continue
    return ""


def _metric(text, maximum):
    try:
        n = float(text)
    except ValueError:
        return None
    return n if math.isfinite(n) and 0 <= n <= maximum else None


def _in_use(device):
    # Don't hold open a GPU which is waiting out its autosuspend delay.
    power = device / "power"
    if read(power / "runtime_status") != "active":
        return False
    return read(power / "control") == "on" or bool(number(power / "runtime_usage"))


def _nvidia(device, model):
    command = ["/usr/bin/nvidia-smi", "-i", device.name,
               "--query-gpu=name,temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw",
               "--format=csv,noheader,nounits"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=1.5, check=True)
        row = next(csv.reader(result.stdout.splitlines(), skipinitialspace=True), [])
    except (OSError, subprocess.SubprocessError, UnicodeError, csv.Error):
        return {}
    if len(row) != 6:
        return {}
    return dict(gpu_model=row[0] or model, gpu_temp=_metric(row[1], 150),
                gpu_usage=_metric(row[2], 100), gpu_used=_metric(row[3], 1e7),
                gpu_total=_metric(row[4], 1e7), gpu_power=_metric(row[5], 5000))


def _drm_metrics(device):
    usage = number(device / "gpu_busy_percent")
    info = {"gpu_usage": usage if usage is not None and usage <= 100 else None}
    for key in ("used", "total"):
        value = read(device / f"mem_info_vram_{key}")
        if re.fullmatch("[0-9]{1,13}", value):
            info["gpu_" + key] = int(value) / 2**20
    for chip in (device / "hwmon").glob("hwmon*"):
        if read(chip / "name") == "amdgpu":
            info["gpu_temp"] = _temperature(chip / "temp1_input")
            power = number(chip / "power1_average")
            info["gpu_power"] = power / 1e6 if power is not None else None
    return info


class Monitor:
    def __init__(self, root=SYS, proc=Path("/proc")):
        self.root, self.proc = root, proc
        self.history = History()
        self._resumed = Event()
        self._ticks = None
        self._sleep = None
        self._low = self._high = None
        self._peaks = {}
        self._gpus = []
        self._scan_at = 0
        self._cpu_model = ""

    def resume(self):
        """May be signalled from GTK; the worker owns all mutable sample data."""
        self._resumed.set()

    def _gpu(self, at):
        if at >= self._scan_at:
            self._gpus = []
            vendors = {"10de": "NVIDIA", "1002": "AMD", "8086": "Intel"}
            for dev in sorted((self.root / "bus/pci/devices").glob("*")):
                if not read(dev / "class").startswith("0x03"):
                    continue
                vendor = read(dev / "vendor").removeprefix("0x")
                if vendor not in vendors:
                    continue
                device_id = read(dev / "device").removeprefix("0x")
                model = _pci_model(vendor, device_id) or vendors[vendor] + " GPU"
                self._gpus.append((dev, vendor, model))
            self._gpus.sort(key=lambda gpu: tuple(vendors).index(gpu[1]))
            self._scan_at = at + 60
        if not self._gpus:
            return {}
        dev, vendor, model = self._gpus[0]
        runtime = read(dev / "power/runtime_status")
        state = {"active": "Active", "suspended": "Inactive", "suspending": "Inactive"}
        info = dict(gpu_model=model, gpu_state=state.get(runtime, "Unavailable"))
        if runtime == "active" and _in_use(dev):
            if vendor == "10de":
                # A process-wide NVML initialization can enumerate other GPUs.
                if all(_in_use(d) for d, v, _ in self._gpus if v == vendor):
                    info.update(_nvidia(dev, model))
            else:
                info.update(_drm_metrics(dev))
        return info

    def sample(self, state):
        at = time.clock_gettime(time.CLOCK_BOOTTIME)
        sleep = at - time.monotonic()
        gap = self._resumed.is_set() or (self._sleep is not None and sleep > self._sleep + 0.5)
        self._sleep = sleep
        if gap:
            self._resumed.clear()
            self._ticks = None
            self._scan_at = 0
        if not self._cpu_model:
            model = re.search(r"^model name\s*:\s*(.+)$", read(self.proc / "cpuinfo"), re.M)
            if model:
                self._cpu_model = model[1].strip()
        ticks = _cpu_ticks(self.proc)
        usage = None
        if ticks and self._ticks:
            total, idle = (a - b for a, b in zip(ticks, self._ticks))
            if total > 0 and 0 <= idle <= total:
                usage = 100 * (total - idle) / total
        self._ticks = ticks
        temp, cores = _cpu_sensors(self.root)
        if temp is not None:
            self._low = temp if self._low is None else min(temp, self._low)
            self._high = temp if self._high is None else max(temp, self._high)

        peaks, channels = [], {}
        for fan in state.fans:
            key = (fan.name, fan.channel)
            if fan.rpm is not None:
                self._peaks[key] = max(fan.rpm, self._peaks.get(key, 0))
            peaks.append(self._peaks.get(key))
            if fan.channel is not None:
                channels[fan.channel] = fan.rpm
            elif fan.name in ("CPU fan", "GPU fan"):
                channels.setdefault(int(fan.name == "GPU fan"), fan.rpm)
        point = Snapshot(at=at, cpu_model=self._cpu_model, cpu_usage=usage,
                         cpu_temp=temp, cpu_min=self._low, cpu_max=self._high,
                         cores=cores, cpu_mhz=_frequency(self.root),
                         fan_rpm=tuple(f.rpm for f in state.fans), fan_peak=tuple(peaks),
                         battery=battery_info(self.root), **self._gpu(at))
        self.history.append(point, channels.get(0), channels.get(1), gap)
        return point
