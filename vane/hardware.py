"""Read Linux thermal data. Only a user-selected platform profile can be written here."""

from dataclasses import dataclass
from pathlib import Path
import os
import re
import shutil
import subprocess

SYS = Path("/sys")
PROFILE = SYS / "firmware/acpi/platform_profile"
ACER = Path("devices/platform/acer-wmi")
CHANNELS = ("CPU fan", "GPU fan")
MODES = ("Quiet", "Balanced", "Performance")
PRESETS = {"Auto": 0, "Quiet": 35, "Normal": 55, "Max": 100}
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

    @property
    def selected(self):
        return next((k for k, v in self.modes.items() if v == self.current), None)

    def blocked(self, mode):
        if mode not in self.modes:
            return "Unavailable on this system"
        if self.acer and self.ac is False and mode != "Balanced":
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


def power_source(root):
    states = [read(p / "online") for p in (root / "class/power_supply").glob("*")
              if read(p / "type") in ("Mains", "USB", "USB_C", "USB_PD")]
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
            rpm = number(path)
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
    if not tool:
        return {}, ""
    try:
        listing = subprocess.run([tool, "list"], capture_output=True, text=True,
                                 timeout=2, check=True, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError):
        return {}, ""
    options = re.findall(r"^\s*(\*?)\s*(power-saver|balanced|performance):",
                         listing.stdout, re.MULTILINE)
    names = {"power-saver": "Quiet", "balanced": "Balanced", "performance": "Performance"}
    return ({names[key]: key for _, key in options},
            next((key for star, key in options if star), ""))


def inspect_system(root=SYS):
    dmi = root / "class/dmi/id"
    product = read(dmi / "product_name")
    vendor = read(dmi / "sys_vendor")
    model = product or vendor or "Linux laptop"
    if vendor and vendor.lower() not in model.lower() and product:
        model = f"{vendor} {product}"
    controller = None
    applied = None
    for path in FAN_FILES:
        local = root / path.relative_to(SYS)
        if local.is_file():
            controller = path
            applied = parse_pair(read(local))
            break
    acer = bool(controller or (root / ACER).exists() or
                re.search(r"acer|predator|\bnitro\b", model, re.I))
    profile = root / PROFILE.relative_to(SYS)
    current = read(profile)
    choices = read(profile.with_name("platform_profile_choices")).split()
    modes = platform_modes(choices, acer)
    backend = "platform"
    if not choices and not acer and root == SYS and not profile.exists():
        modes, current = daemon_profiles()
        backend = "daemon"
    return State(model, power_source(root), fan_sensors(root, controller is not None),
                 controller, applied, modes, current, acer, backend)


def switch_mode(label):
    """Recheck capabilities at click time and verify the actual profile afterward."""
    state = inspect_system()
    reason = state.blocked(label)
    if reason:
        raise RuntimeError(reason)
    if label == state.selected:
        return
    target = state.modes[label]
    if state.backend == "daemon":
        args = ["powerprofilesctl", "set", target]
        payload = None
    else:
        args = ["/usr/bin/tee", str(PROFILE)]
        if not os.access(PROFILE, os.W_OK):
            if not Path("/usr/bin/pkexec").exists():
                raise RuntimeError("Install PolicyKit (pkexec) to change system modes.")
            args.insert(0, "/usr/bin/pkexec")
        payload = target + "\n"
    try:
        proc = subprocess.run(args, input=payload, text=True, capture_output=True, timeout=90)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Mode change timed out.") from exc
    if proc.returncode == 126:
        raise RuntimeError("Authentication cancelled.")
    if proc.returncode:
        detail = proc.stderr.strip().splitlines()
        raise RuntimeError(detail[-1][:160] if detail else "Mode change was declined.")
    if inspect_system().selected != label:
        raise RuntimeError("The driver did not confirm this mode. Check AC power and try again.")
