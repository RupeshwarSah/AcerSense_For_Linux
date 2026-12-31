"""Read-only discovery for platform keyboard LEDs and ACPI battery controls."""
from dataclasses import dataclass
import os
import re


# The helper has a self-contained copy. A parity test guards against divergence.
LIMIT_OPS = ("brightness", "start", "end", "charge_type", "conservation")


def _plain(path):
    return path.is_file() and not path.is_symlink() and path.resolve(strict=True) == path


def _level(path, read):
    raw = read(path) if _plain(path) else ""
    if not re.fullmatch(r"(?:0|[1-9][0-9]{0,2})", raw):
        raise ValueError("Invalid level")
    return int(raw)


def _bound(root, device, driver, module):
    path = root / "bus/platform/drivers" / driver
    mod = root / "module" / module
    return ((device / "driver").is_symlink() and (device / "driver").resolve() == path
            and (path / "module").is_symlink() and (path / "module").resolve() == mod
            and (mod / "initstate").read_text(encoding="ascii").strip() == "live")


def _light(root, read):
    leds = list((root / "class/leds").glob("*kbd_backlight*"))
    if len(leds) != 1 or not re.fullmatch(r"[\w.:-]{1,64}:kbd_backlight", leds[0].name, re.ASCII):
        return {}
    light = leds[0].resolve(strict=True)
    device = light.parent.parent
    if (not light.is_relative_to(root / "devices/platform") or light.parent.name != "leds"
            or light.name != leds[0].name or (light / "device").resolve() != device
            or not (device / "driver").is_symlink()
            or (device / "driver").resolve(strict=True).parent != root / "bus/platform/drivers"
            or (light / "multi_intensity").exists()):
        return {}
    trigger = light / "trigger"
    if os.path.lexists(trigger):
        if not _plain(trigger) or [s for s in read(trigger).split() if "[" in s or "]" in s] != ["[none]"]:
            return {}
    path = light / "brightness"
    high = _level(light / "max_brightness", read)
    level = _level(path, read)
    if not 1 <= high <= 255 or level > high:
        return {}
    return {"brightness": (path, level, tuple(range(high + 1)))}


def _modes(path, read, allowed):
    fields = read(path).split() if _plain(path) else []
    choices = tuple(s.strip("[]") for s in fields)
    if not set(choices) <= set(allowed) or len(choices) != len(set(choices)):
        raise ValueError("Unknown mode")
    current, = [s for s, field in zip(choices, fields) if field != s]
    if "[" + current + "]" not in fields:
        raise ValueError("Invalid selection")
    return current, tuple(s for s in choices if s != "Fast")


def _charge(root, read):
    vendor = read(root / "class/dmi/id/sys_vendor")
    if vendor not in ("LENOVO", "Dell Inc."):
        return {}
    supplies = root / "class/power_supply"
    if [p.name for p in supplies.iterdir() if read(p / "type") == "Battery"] != ["BAT0"]:
        return {}
    bat = (supplies / "BAT0").resolve(strict=True)
    device = bat.parent.parent
    platform = root / "devices/platform"
    drivers = root / "bus/platform/drivers"
    if (not bat.is_relative_to(root / "devices") or bat != device / "power_supply/BAT0"
            or device.name != "PNP0C0A:00" or (bat / "device").resolve() != device
            or (device / "physical_node/driver").resolve(strict=True) != drivers / "acpi-battery"
            or read(bat / "present") != "1" or read(bat / "scope") not in ("", "System")):
        return {}
    think = _bound(root, platform / "thinkpad_acpi", "thinkpad_acpi", "thinkpad_acpi")
    idea = _bound(root, platform / "VPC2004:00", "ideapad_acpi", "ideapad_laptop")
    dell = _bound(root, platform / "dell-laptop", "dell-laptop", "dell_laptop")
    if sum((think, idea, dell)) != 1 or dell != (vendor == "Dell Inc."):
        return {}
    mode = bat / "charge_types"
    first = bat / "charge_control_start_threshold"
    last = bat / "charge_control_end_threshold"
    if idea:
        if first.exists() or last.exists():
            return {}
        active, choices = _modes(mode, read, ("Standard", "Long_Life", "Fast"))
        if set(choices) != {"Standard", "Long_Life"} or active not in choices:
            return {}
        return {"conservation": (mode, active, choices)}
    start, end = _level(first, read), _level(last, read)
    lower, gap = (50, 5) if dell else (0, 1)
    if not lower <= start <= end - gap or end > 100:
        return {}
    controls = {}
    if dell:
        active, choices = _modes(mode, read, ("Standard", "Adaptive", "Custom", "Trickle", "Fast"))
        if active not in choices or "Custom" not in choices:
            return {}
        controls["charge_type"] = (mode, active, choices)
        if active != "Custom":
            return controls
    elif mode.exists():
        return {}
    controls["start"] = (first, start, tuple(range(lower, end - gap + 1)))
    controls["end"] = (last, end, tuple(range(start + gap, 101)))
    return controls


def _controls(root, read):
    if os.path.lexists(root / "devices/platform/acer-wmi") or read(root / "class/dmi/id/sys_vendor") == "Acer":
        return {}
    result = {}
    for check in (_light, _charge):
        try:
            result.update(check(root, read))
        except (ValueError, RuntimeError, OSError):
            continue
    return result


@dataclass(frozen=True)
class Control:
    op: str
    title: str
    value: int | str
    choices: tuple[int | str, ...]
    index: int = 0

    def request(self, value):
        if type(value) is not type(self.value) or value not in self.choices:
            raise ValueError("Unsupported setting.")
        return dict(op=self.op, index=self.index, value=value, before=self.value)


def discover(root, read):
    titles = {"brightness": "Keyboard brightness", "start": "Start charging below (%)",
              "end": "Stop charging at (%)", "charge_type": "Charging mode",
              "conservation": "Battery conservation"}
    return tuple(Control(op, titles[op], current, choices)
                 for op, (_, current, choices) in _controls(root, read).items())
