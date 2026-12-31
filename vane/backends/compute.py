"""Read-only processor, memory and graphics telemetry, independent of GTK."""
from collections import defaultdict
import re

from ..hardware import read, number


def counter(path):
    text = read(path)
    return int(text) if re.fullmatch(r"[0-9]{1,20}", text) else None


def accounting(proc):
    """Guest time is already in user/nice. Include idle and iowait as idle."""
    result = {}
    for line in read(proc / "stat").splitlines():
        parts = line.split()
        if not parts or not re.fullmatch(r"cpu[0-9]{0,5}", parts[0]):
            continue
        values = parts[1:9]
        if len(values) >= 4 and all(re.fullmatch("[0-9]{1,20}", n) for n in values):
            ticks = list(map(int, values))
            result[parts[0]] = sum(ticks), sum(ticks[3:5])
    return result


def utilization(now, previous):
    busy = {}
    for key in now.keys() & previous.keys():
        total, idle = (a - b for a, b in zip(now[key], previous[key]))
        if total > 0 and 0 <= idle <= total and all(a >= b for a, b in zip(now[key], previous[key])):
            busy[key] = 100 * (total - idle) / total
    return busy


def memory(proc):
    table = dict(re.findall(r"^(MemTotal|MemAvailable):\s*([0-9]{1,14}) kB$",
                            read(proc / "meminfo"), re.M))
    if len(table) == 2:
        size, free = int(table["MemTotal"]), int(table["MemAvailable"])
        if size and free <= size:
            return (size - free) / 2**20, size / 2**20
    return None


def batches(lines, label, items, length=4):
    for i in range(0, len(items), length):
        lines.append((label if i == 0 else "    ") + "   ·   " + "     ".join(items[i:i + length]))


class Compute:
    def __init__(self, root, proc):
        self.root, self.proc = root, proc
        self.previous = {}
        self.energy = {}
        self.topology = {}
        self.bounds = {}

    def reset(self):
        self.previous.clear()
        self.energy.clear()
        self.topology.clear()

    def power(self, at):
        new, watts = {}, []
        for zone in (self.root / "class/powercap").glob("intel-rapl:*"):
            if not re.fullmatch(r"package-[0-9]+", read(zone / "name")):
                continue
            uj = counter(zone / "energy_uj")
            if uj is None:
                self.energy = {}
                return None
            new[zone.name] = (uj, at)
            if zone.name in self.energy:
                prev, timestamp = self.energy[zone.name]
                elapsed = at - timestamp
                if uj >= prev and 0.05 <= elapsed <= 30:
                    watts.append((uj - prev) / (1e6 * elapsed))
        self.energy = new
        if watts and len(new) == len(watts) and sum(watts) <= 5000:
            return sum(watts)
        return None

    def processors(self):
        ticks = accounting(self.proc)
        busy = utilization(ticks, self.previous)
        self.previous = ticks
        lines, metrics = [], {}
        ids = sorted((c for c in ticks if c != "cpu"), key=lambda c: int(c[3:]))
        folder = self.root / "devices/system/cpu"
        if ids and set(ids) != self.topology.keys():
            self.topology = {c: tuple(number(folder / c / "topology" / f)
                                      for f in ("physical_package_id", "core_id")) for c in ids}
        if ids:
            mapped = all(None not in pair for pair in self.topology.values())
            summary = f"{len(ids)} logical processor" + ("s" if len(ids) > 1 else "")
            if mapped:
                count = len(set(self.topology.values()))
                suffix = "s" if count > 1 else ""
                summary = f"{count} physical core{suffix}   ·   " + summary
            lines.append(summary)
            groups = defaultdict(list)
            for c in ids:
                if c in busy:
                    groups[self.topology[c] if mapped else c].append(busy[c])
            items = []
            for key, values in sorted(groups.items()):
                load = sum(values) / len(values)
                name = f"{key[0]}.{key[1]}" if mapped else key
                items.append(f"{name}   {load:.0f}%")
            batches(lines, "Package.core" if mapped else "Threads", items)
            count = max((v for c in ids if (v := counter(folder / c / "thermal_throttle"
                                                          / "package_throttle_count")) is not None),
                        default=None)
            if count is not None:
                lines.append(f"Package throttle events since boot   ·   {count} peak counter")
        ram = memory(self.proc)
        if ram:
            used, total = ram
            metrics["memory_usage"] = used * 100 / total
            lines.append(f"Memory   ·   {used:.1f} of {total:.1f} GiB in use")
        return busy.get("cpu"), lines, metrics

    def ranges(self, metrics, lines):
        for key, label, suffix in (("cpu_usage", "CPU load", "%"), ("cpu_mhz", "CPU frequency", " MHz"),
                                   ("cpu_power", "Package power", " W")):
            if key in metrics:
                value = metrics[key]
                low, high = self.bounds.get(key, (value, value))
                low, high = self.bounds[key] = (min(low, value), max(high, value))
                lines.append(f"{label}   ·   {value:.1f}{suffix}    Session {low:.1f}–{high:.1f}{suffix}")


def gpu_clock(device, driver):
    if driver == "i915":
        files = list(device.glob("drm/card*/gt/gt*/rps_act_freq_mhz"))
        if not files:
            files = device.glob("drm/card*/gt_act_freq_mhz")
    elif driver == "xe":
        files = device.glob("tile*/gt*/freq0/act_freq")
    else:
        return None
    return max((v for p in files if (v := number(p)) is not None and v < 20000), default=None)


def graphics_lines(records, lines, metrics):
    for i, (driver, data) in enumerate(records, start=1):
        lines.append(f"GPU {i}   ·   {data['gpu_model']}   ·   {driver}   ·   {data['gpu_state']}")
        parts = []
        for key, label, suffix in (("temp", "", " °C"), ("usage", "Load ", "%"), ("mhz", "", " MHz"),
                                    ("power", "Reported ", " W"), ("used", "VRAM used ", " MiB"),
                                    ("total", "VRAM total ", " MiB")):
            value = data.get("gpu_" + key)
            if value is not None:
                metrics[f"gpu{i}_{key}"] = value
                parts.append(f"{label}{value:.1f}{suffix}")
        if parts:
            lines.append("    " + "   ·   ".join(parts))
