"""Read Linux hardware. All direct writes are delegated to the session helper."""

from dataclasses import dataclass
from pathlib import Path
from .backends import vendor as manufacturers, limits, power, registry, acer as acer_backend
import re
import shutil
import subprocess

SYS = Path("/sys")
PROFILE = SYS / "firmware/acpi/platform_profile"
ACER = Path("devices/platform/acer-wmi")
CHANNELS = ("CPU fan", "GPU fan")
MODES = ("Quiet", "Balanced", "Performance")
FAN_MODES = ("Automatic", "Custom", "High")
FAN_FILES = tuple(SYS / ACER / group / "fan_speed"
                  for group in ("predator_sense", "nitro_sense"))


def read(path):
    try:
        return path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return ""


def number(path):
    value = read(path)
    return int(value) if re.fullmatch(r"[0-9]{1,9}", value) else None


def parse_pair(text):
    if not re.fullmatch(r"[0-9]{1,3},[0-9]{1,3}", text):
        return None
    pair = tuple(map(int, text.split(",")))
    return pair if max(pair) <= 100 else None


def fan_command(path, values):
    """Render only a recognized driver path and two integer percentages."""
    if path not in FAN_FILES or len(values) != 2 or not all(
            type(n) is int and 0 <= n <= 100 for n in values):
        raise ValueError("Invalid fan controller or target")
    return f"echo {values[0]},{values[1]} | sudo tee {path}"


@dataclass(frozen=True)
class Fan:
    name: str
    rpm: int | None
    channel: int | None = None
    temperature: int | None = None


@dataclass(frozen=True)
class State:
    model: str
    ac: bool | None
    fans: tuple[Fan, ...]
    controller: Path | None
    applied: tuple[int, int] | None
    modes: dict[str, str]
    current: str
    acer: bool
    backend: str
    limiter: bool | None = None
    driver: bool = False
    report: registry.Report | None = None

    @property
    def selected(self):
        return next((k for k, v in self.modes.items() if v == self.current), None)

    def blocked(self, mode):
        if mode not in self.modes:
            return "Unavailable on this system"
        if self.acer and self.ac is not True and mode != "Balanced":
            return "Connect AC power to use this mode"
        return ""


def platform_modes(choices, acer):
    # Linuwu-Sense's PLATFORM_PROFILE_PERFORMANCE is Acer Turbo, even
    # when balanced-performance is absent. Never fall back to it on Acer.
    names = {
        "Quiet": ("quiet",) if acer else ("quiet", "low-power"),
        "Balanced": ("balanced",),
        "Performance": ("balanced-performance",) if acer else
                       ("performance", "balanced-performance"),
    }
    result = {}
    for label, preferred in names.items():
        for key in preferred:
            if key in choices:
                result[label] = key
                break
    return result


def power_source(root, acer=False):
    states = [read(p / "online") for p in (root / "class/power_supply").glob("*")
              if read(p / "type") in (("Mains",) if acer else ("Mains", "USB", "USB_C", "USB_PD"))]
    return True if "1" in states else False if "0" in states else None


def fan_sensors(root, controllable):
    channels = {}
    extra = []
    for chip in sorted((root / "class/hwmon").glob("hwmon*")):
        chip_name = read(chip / "name") or chip.name
        is_acer = chip_name in ("acer", "acer_wmi", "acer-wmi")
        for path in sorted(chip.glob("fan*_input")):
            match = re.fullmatch(r"fan([0-9]+)_input", path.name)
            if not match:
                continue
            index = int(match[1])
            runtime = read(chip / "device/power/runtime_status")
            rpm = None if runtime in ("suspended", "suspending") else number(path)
            if is_acer and index in (1, 2):
                temp = number(chip / f"temp{index}_input")
                celsius = round(temp / 1000) if temp and temp < 150000 else None
                channels[index] = Fan(CHANNELS[index-1], rpm,
                                      index-1 if controllable else None, celsius)
            else:
                name = read(chip / f"fan{index}_label") or f"{chip_name} · Fan {index}"
                extra.append(Fan(name, rpm))
    if controllable:
        # The controller takes two values even if one tachometer is missing.
        for index in (1, 2):
            channels.setdefault(index, Fan(CHANNELS[index-1], None, index-1))
    return tuple([channels[k] for k in sorted(channels)] + extra)


def daemon_profiles():
    """Fallback for non-Acer machines with power-profiles-daemon only."""
    tool = shutil.which("powerprofilesctl")
    if tool != "/usr/bin/powerprofilesctl":
        return {}, ""
    try:
        listing = subprocess.run([tool, "list"], capture_output=True, text=True,
                                 timeout=2, check=True, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError):
        return {}, ""
    options = re.findall(r"^\s*(\*?)\s*(power-saver|balanced|performance):",
                         listing.stdout, re.MULTILINE)
    names = {"power-saver": "Quiet", "balanced": "Balanced", "performance": "Performance"}
    return ({names[key]: key for _, key in options},
            next((key for star, key in options if star), ""))


def legion(root):
    return any((root / p).exists() for p in ("module/legion_laptop", "bus/platform/drivers/legion"))


def restricted_profiles(root, read):
    brand = " ".join(read(root / "class/dmi/id" / key).lower()
                     for key in ("sys_vendor", "product_name", "product_family"))
    if any((root / "bus" / b / "drivers" / d).exists() for b in ("platform", "wmi")
           for d in ("hp-wmi", "alienware-wmi-wmax")):
        return True
    if legion(root) or not brand.strip() or "alienware" in brand or "omen" in brand:
        return True
    if any((root / "module" / driver).exists() for driver in ("hp_wmi", "alienware_wmi_wmax")):
        return True
    if any((root / "bus/platform/drivers" / d).exists() for d in ("hp-wmi", "alienware-wmi")):
        return True
    return any(read(p).lower().startswith(("hp-wmi", "alienware"))
               for p in (root / "class/platform-profile").glob("*/name"))


def inspect_system(root=SYS, managers=None):
    dmi = root / "class/dmi/id"
    product = read(dmi / "product_name")
    vendor = read(dmi / "sys_vendor")
    model = product or vendor or "Linux laptop"
    if vendor and vendor.lower() not in model.lower() and product:
        model = f"{vendor} {product}"
    report = registry.discover(root, read)
    controller = None
    applied = None
    for path in FAN_FILES:
        local = root / path.relative_to(SYS)
        if report.permits("fan") and path.parent.name == report.group and local.is_file():
            controller = path
            applied = parse_pair(read(local))
            break
    acer = bool(controller or (root / ACER).exists() or
                re.search(r"acer|predator|\bnitro\b", model, re.I))
    profile = root / PROFILE.relative_to(SYS)
    current = read(profile)
    choices = read(profile.with_name("platform_profile_choices")).split()
    modes = platform_modes(choices, acer)
    if managers is None:
        managers = power.discover() if root == SYS else power.Managers()
    blocked = set(manufacturers.annotate(report, root, read))
    if restricted_profiles(root, read):
        blocked.add("profile")
        report.issues.append("Unverified firmware profile mapping. Profile changes disabled.")
    if legion(root):
        blocked.add("brightness")
    report.services = managers.names
    if set(managers.names).intersection(power.FAN_UNITS):
        blocked.add("fan")
        report.issues.append("Another service manages cooling. Vane will only monitor fans.")
    if set(managers.names).intersection(power.LIGHT_UNITS):
        blocked.update(("timeout", "zones", "effect", "brightness"))
        report.issues.append("Another service manages lighting. Changes are disabled.")
    if managers.problem and not managers.names:
        blocked.update(("fan", "timeout", "zones", "effect", "brightness"))
    if managers.problem:
        blocked.add("battery")
        report.issues.append(managers.problem)
    if not acer and len(list((root / "class/platform-profile").glob("platform-profile*"))) > 1:
        modes = {}
        report.issues.append("Multiple platform drivers. Direct profile control disabled.")
    modes, current, backend = power.select(managers, acer, modes, current)
    controls = limits.discover(root, read)
    if managers.problem:
        controls = ()
    for key in blocked:
        report.capabilities.pop(key, None)
    if "profile" in blocked:
        modes = {}
    if "fan" in blocked:
        controller = applied = None
    controls = tuple(c for c in controls if c.op not in blocked)
    report.extras["controls"] = controls
    for op in {c.op for c in controls}:
        report.add(op, "Linux class device", "control")
    driver = bool(report.group)
    if acer and not (driver and acer_backend.profile_provider(root, read)):
        modes = {}
        report.issues.append("No verified Acer platform profile provider")
    if modes:
        report.add("profile", backend, "control")
    limiter = None
    if report.permits("battery"):
        raw = read(root / ACER / report.group / "battery_limiter")
        limiter = {"0": False, "1": True}.get(raw)
        if limiter is None:
            report.capabilities.pop("battery")
            report.issues.append("Battery limiter state unavailable")
    if controller and applied is None:
        report.capabilities.pop("fan")
        report.issues.append("No valid fan target readback")
    return State(model, power_source(root, acer), fan_sensors(root, controller is not None),
                 controller, applied, modes, current, acer, backend, limiter, driver, report)


def profile_request(state, label):
    reason = state.blocked(label)
    if reason:
        raise RuntimeError(reason)
    return {"op": "service_profile" if state.backend == "service" else "profile", "mode": label}