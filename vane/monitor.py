"""Read-only Linux monitoring. Call sample() from a single worker, never GTK."""

from collections import deque
import csv
import shutil
from dataclasses import dataclass, field
from functools import lru_cache
import math
from pathlib import Path
import re
import subprocess
from threading import Event, Lock
import time

from .backends import compute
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
    batteries: tuple[Battery, ...] = ()
    details: tuple[str, ...] = ()
    metrics: dict[str, float] = field(default_factory=dict, hash=False)
    gpu_mhz: float | None = None
    cpu_power: float | None = None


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
        values = dict(zip(self.KEYS, values))
        values.update({key: value for key, value in sample.metrics.items()
                       if re.fullmatch(r"memory_usage|cpu_power|gpu[1-9][0-9]?_(temp|usage|power)|battery[1-9][0-9]?_power", key)})
        values.update({f"fan{i}_rpm": v for i, v in enumerate(sample.fan_rpm[:64], 1)})
        at = sample.at
        with self._lock:
            while self._points and self._points[0][0] < at - self.SECONDS:
                self._points.popleft()
            if self._points:
                last = self._points[-1][0]
                if gap:
                    self._points.append(((last + at) / 2, {}))
                elif int(last) == int(at):
                    # Refresh clicks should not displace the full 15-minute window.
                    self._points.pop()
            self._points.append((at, values))

    def series(self, key, seconds):
        """Return (seconds before latest sample, value) in chronological order."""
        with self._lock:
            if not self._points:
                return ()
            latest = self._points[-1][0]
            return tuple((latest - at, values.get(key)) for at, values in self._points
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
    return next(iter(batteries(root)), None)


def batteries(root=SYS):
    return tuple(_pack(p) for p in sorted((root / "class/power_supply").glob("*"))
                 if read(p / "type") == "Battery" and read(p / "scope") != "Device"
                 and read(p / "present") in ("", "1"))


def _pack(bat):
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


def _temperature(path):
    raw = number(path)
    return raw / 1000 if raw and raw < 150000 else None


def _cpu_sensors(root, lines, metrics):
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
            elif re.fullmatch(r"Tctl|Tccd[0-9]+", name) and value is not None:
                description = "control reading" if name == "Tctl" else "chiplet"
                lines.append(f"{name}   ·   {value:.1f} °C   ·   {description}")
                metrics[name] = value
            elif re.fullmatch(r"Core [0-9]{1,5}", name):
                cores.append((name, value))
    if not packages:
        for zone in (root / "class/thermal").glob("thermal_zone*"):
            if read(zone / "type") == "x86_pkg_temp":
                value = _temperature(zone / "temp")
                if value is not None:
                    packages.append(value)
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
               "--query-gpu=name,temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw,clocks.current.graphics",
               "--format=csv,noheader,nounits"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=1.5, check=True,
                                stdin=subprocess.DEVNULL, cwd="/", env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
        row = next(csv.reader(result.stdout.splitlines(), skipinitialspace=True), [])
    except (OSError, subprocess.SubprocessError, UnicodeError, csv.Error):
        return {}
    if len(row) not in (6, 7):
        return {}
    return dict(gpu_model=row[0] or model, gpu_temp=_metric(row[1], 150),
                gpu_usage=_metric(row[2], 100), gpu_used=_metric(row[3], 1e7),
                gpu_total=_metric(row[4], 1e7), gpu_power=_metric(row[5], 5000),
                gpu_mhz=_metric(row[6], 20000) if len(row) == 7 else None)


def _drm_metrics(device, driver):
    usage = number(device / "gpu_busy_percent")
    info = {"gpu_usage": usage if usage is not None and usage <= 100 else None}
    for key in ("used", "total"):
        value = read(device / f"mem_info_vram_{key}")
        if re.fullmatch("[0-9]{1,13}", value):
            info["gpu_" + key] = int(value) / 2**20
    info["gpu_mhz"] = compute.gpu_clock(device, driver)
    for chip in (device / "hwmon").glob("hwmon*"):
        if read(chip / "name") == "amdgpu":
            info["gpu_temp"] = _temperature(chip / "temp1_input")
            clock = compute.counter(chip / "freq1_input")
            if clock is not None and clock < 20_000_000_000:
                info["gpu_mhz"] = clock / 1e6
            power = compute.counter(chip / "power1_average")
            info["gpu_power"] = power / 1e6 if power is not None and power <= 5e9 else None
    return info


class Monitor:
    def __init__(self, root=SYS, proc=Path("/proc")):
        self.root, self.proc = root, proc
        self.history = History()
        self._resumed = Event()
        self.compute = compute.Compute(root, proc)
        self._sleep = None
        self._low = self._high = None
        self._peaks = {}
        self._gpus = []
        self._scan_at = self._storage_at = 0
        self._storage = None
        self._cpu_model = ""

    def resume(self):
        """May be signalled from GTK; the worker owns all mutable sample data."""
        self._resumed.set()

    def _gpu(self, at, lines, metrics):
        if at >= self._scan_at:
            self._gpus = []
            vendors = {"10de": "NVIDIA", "1002": "AMD", "8086": "Intel"}
            for dev in sorted((self.root / "bus/pci/devices").glob("*")):
                if not re.fullmatch(r"[0-9a-fA-F]{4,8}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7]", dev.name):
                    continue
                if not read(dev / "class").startswith("0x03"):
                    continue
                vendor = read(dev / "vendor").removeprefix("0x")
                if vendor not in vendors:
                    continue
                device_id = read(dev / "device").removeprefix("0x")
                model = _pci_model(vendor, device_id) or vendors[vendor] + " GPU"
                self._gpus.append((dev, vendor, model))
            self._gpus.sort(key=lambda gpu: tuple(vendors).index(gpu[1]))
            self._scan_at = at + 10
        records = []
        for dev, vendor, model in self._gpus:
            runtime = read(dev / "power/runtime_status")
            states = {"active": "Active", "suspended": "Inactive", "suspending": "Inactive"}
            info = dict(gpu_model=model, gpu_state=states.get(runtime, "Unavailable"))
            try:
                driver = (dev / "driver").resolve(strict=True).name
            except (OSError, RuntimeError):
                driver = "Driver unknown"
            if _in_use(dev):
                if vendor == "10de" and driver in ("nvidia", "Driver unknown"):
                    # A process-wide NVML initialization can enumerate other GPUs.
                    if all(_in_use(d) for d, v, _ in self._gpus if v == vendor):
                        info.update(_nvidia(dev, model))
                else:
                    info.update(_drm_metrics(dev, driver))
            records.append((driver, info))
        compute.graphics_lines(records, lines, metrics)
        return records[0][1] if records else {}

    def sample(self, state):
        at = time.clock_gettime(time.CLOCK_BOOTTIME)
        sleep = at - time.monotonic()
        gap = self._resumed.is_set() or (self._sleep is not None and sleep > self._sleep + 0.5)
        self._sleep = sleep
        if gap:
            self._resumed.clear()
            self.compute.reset()
            self._scan_at = 0
        if not self._cpu_model:
            model = re.search(r"^model name\s*:\s*(.+)$", read(self.proc / "cpuinfo"), re.M)
            if model:
                self._cpu_model = model[1].strip()
        usage, lines, metrics = self.compute.processors()
        if self.root == SYS and at >= self._storage_at:
            self._storage_at = at + 60
            try:
                total, used, _ = shutil.disk_usage("/")
                self._storage = (used / 2**30, total / 2**30) if total else None
            except OSError:
                self._storage = None
        if self._storage:
            used, total = self._storage
            metrics.update(storage_usage=100 * used / total, storage_used=used, storage_total=total)
        temp, cores = _cpu_sensors(self.root, lines, metrics)
        power = self.compute.power(at)
        mhz = _frequency(self.root)
        for key, value in (("cpu_power", power), ("cpu_mhz", mhz), ("cpu_usage", usage)):
            if value is not None:
                metrics[key] = value
        self.compute.ranges(metrics, lines)
        gpu = self._gpu(at, lines, metrics)
        packs = batteries(self.root)
        for i, pack in enumerate(packs, start=1):
            if pack.watts is not None:
                metrics[f"battery{i}_power"] = pack.watts
            if pack.percent is not None:
                metrics[f"battery{i}_charge"] = pack.percent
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
                         cores=cores, cpu_mhz=mhz, cpu_power=power,
                         fan_rpm=tuple(f.rpm for f in state.fans), fan_peak=tuple(peaks),
                         battery=packs[0] if packs else None, batteries=packs,
                         details=tuple(lines), metrics=metrics, **gpu)
        self.history.append(point, channels.get(0), channels.get(1), gap)
        return point
