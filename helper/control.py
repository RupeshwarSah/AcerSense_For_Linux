#!/usr/bin/python3 -ISB
"""Root-owned standalone program. No imports from Vane or user site packages."""
import fcntl
import json
import os
from pathlib import Path
import re
import select
import stat
import sys
import time

EXEC = Path("/usr/libexec/vane-helper")
SYS = Path("/sys")
DEVICE = Path("devices/platform/acer-wmi")
MAX_FRAME = 512
PPD = ("org.freedesktop.UPower.PowerProfiles", "net.hadess.PowerProfiles")
FAN_UNITS = ("fancontrol.service", "nbfc_service.service", "coolercontrold.service",
             "thinkfan.service", "legiond.service", "asusd.service")
LIGHT_UNITS = ("openrgb.service", "openrgb-server.service", "asusd.service", "legiond.service")
UNITS = FAN_UNITS + LIGHT_UNITS + ("tlp.service", "auto-cpufreq.service", "asusd.service", "legiond.service",
         "tuned.service", "tuned-ppd.service", "power-profiles-daemon.service")


# This allowlist is part of the installed executable. No configuration or
# compatibility data from the desktop process can authorize a write.
ACER_MODELS = {
    "predator_sense": frozenset("Predator " + model for model in (
        "PHN16-71", "PHIN16-71", "PHN16-72", "PHN16-73", "PH16-72", "PH18-71",
        "PH18-73", "PTX17-71")),
    "nitro_sense": frozenset("Nitro " + model for model in (
        "AN16-41", "AN16-42", "AN16-43", "AN17-51", "AN515-57", "AN515-58",
        "AN517-41", "AN517-54", "ANV16-41", "ANV16-71")),
}
LINUWU_REVISION = "168E4B20C273E3937117FDF"
LINUWU_DEFAULTS = {
    "force_series": "0", "force_caps": "-1", "predator_v4": "N",
    "nitro_v4": "N", "experimental_ph315_predator_v4": "N", "ec_raw_mode": "N",
}


class Denied(ValueError):
    pass


def require(test, message="Invalid hardware request."):
    if not test:
        raise Denied(message)


def unique(items):
    result = dict(items)
    require(len(result) == len(items))
    return result


def decode(frame, serial=None):
    require(isinstance(frame, (bytes, bytearray)) and 0 < len(frame) < MAX_FRAME)
    require(b"\n" not in frame and b"\r" not in frame)
    try:
        request = json.loads(frame.decode("ascii"), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise Denied("Malformed request.") from None
    require(type(request) is dict and type(request.get("op")) is str)
    if serial is not None:
        seq = request.pop("id", None)
        require(type(seq) is int and seq == serial, "Unexpected request number.")
    validate(request)
    return request


def integer(n, maximum):
    return type(n) is int and 0 <= n <= maximum


def validate(req):
    """Convert a single typed operation into a canonical driver value."""
    require(type(req) is dict and type(req.get("op")) is str)
    op = req["op"]
    if op in LIMIT_OPS:
        require(req.keys() == {"op", "index", "before", "value"} and integer(req["index"], 0))
        for n in (req["before"], req["value"]):
            if op in ("conservation", "charge_type"):
                allowed = ("Standard", "Long_Life") if op == "conservation" else (
                    "Standard", "Adaptive", "Trickle", "Custom")
                require(type(n) is str and n in allowed)
            else:
                require(integer(n, 255 if op == "brightness" else 100))
        return req["value"]
    if op == "restore":
        require(req.keys() == {"op", "cpu", "gpu", "ac"} and type(req["ac"]) is bool)
        require(integer(req["cpu"], 100) and integer(req["gpu"], 100)
                and (req["cpu"] or req["gpu"]))
        return "0,0"
    if op == "fan":
        require(req.keys() == {"op", "cpu", "gpu", "confirmed"})
        a, b = req["cpu"], req["gpu"]
        require(integer(a, 100) and integer(b, 100) and type(req["confirmed"]) is bool)
        require(req["confirmed"] or not (0 < a < 40 or 0 < b < 40),
                "Confirm low fixed fan speeds before applying.")
        return f"{a},{b}"
    if op in ("profile", "service_profile"):
        require(req.keys() == {"op", "mode"})
        require(req["mode"] in ("Balanced", "Quiet", "Performance"))
        return req["mode"]
    if op in ("battery", "timeout"):
        require(req.keys() == {"op", "enabled"} and type(req["enabled"]) is bool)
        return "1" if req["enabled"] else "0"
    if op == "zones":
        require(req.keys() == {"op", "colors", "brightness"})
        colors = req["colors"]
        require(type(colors) is list and len(colors) == 4 and
                all(type(c) is str and re.fullmatch("[0-9a-f]{6}", c) for c in colors))
        require(integer(req["brightness"], 100))
        return ",".join(colors + [str(req["brightness"])])
    if op == "effect":
        require(req.keys() == {"op", "values"})
        v = req["values"]
        require(type(v) is list and len(v) == 7)
        require(all(integer(n, limit) for n, limit in zip(v, (7, 9, 100, 2, 255, 255, 255))))
        mode, speed, _, direction, *rgb = v
        require(mode >= 1 and (mode != 1 or speed == 0))
        require((direction != 0) == (mode in (3, 4)))
        require(mode not in (2, 3) or not any(rgb))
        return ",".join(map(str, v))
    raise Denied("Unsupported operation.")


def read(path):
    try:
        return path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return ""


def acer_group(root):
    """Recheck model, bound driver, revision and interface for each request."""
    if read(root / "class/dmi/id/sys_vendor") != "Acer":
        return None
    model = read(root / "class/dmi/id/product_name")
    group = next((key for key, models in ACER_MODELS.items() if model in models), None)
    if group is None:
        return None
    device = root / DEVICE
    module = root / "module/linuwu_sense"
    link = device / "driver/module"
    try:
        if not link.is_symlink() or link.resolve(strict=True) != module:
            return None
        # Count even dangling links as conflicting groups.
        groups = {entry.name for entry in device.iterdir() if entry.name in ACER_MODELS}
        interface = device / group
        if groups != {group} or not interface.is_dir() or interface.resolve(strict=True) != interface:
            return None
    except (OSError, RuntimeError):
        return None
    if read(module / "initstate") != "live" or read(module / "srcversion") != LINUWU_REVISION:
        return None
    if any(read(module / "parameters" / key) != value for key, value in LINUWU_DEFAULTS.items()):
        return None
    return group


def acer_profile_provider(root):
    """A global ACPI profile write can affect every registered provider."""
    try:
        providers = list((root / "class/platform-profile").iterdir())
        if len(providers) != 1 or read(providers[0] / "name") != "acer-wmi":
            return False
        link = providers[0] / "device"
        return link.is_symlink() and link.resolve(strict=True) == root / DEVICE
    except (OSError, RuntimeError):
        return False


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


def destination(root, op, value):
    device = root / DEVICE
    model = read(root / "class/dmi/id/product_name")
    vendor = read(root / "class/dmi/id/sys_vendor")
    if op == "profile":
        require(not restricted_profiles(root, read), "Unverified platform mode mapping.")
        profile = root / "firmware/acpi/platform_profile"
        options = read(profile.with_name("platform_profile_choices")).split()
        acer = os.path.lexists(device) or re.search(r"acer|predator|\bnitro\b", vendor + " " + model, re.I)
        if acer:
            require(acer_group(root) and acer_profile_provider(root),
                    "Unverified Acer profile provider or hardware.")
        if not acer:
            require(len(list((root / "class/platform-profile").glob("platform-profile*"))) <= 1,
                    "Multiple platform providers.")
        if not acer and not profile.exists() and not options:
            return None, {"Quiet": "power-saver", "Balanced": "balanced",
                          "Performance": "performance"}[value]
        if acer and value != "Balanced":
            require(any(read(p / "type") == "Mains" and read(p / "online") == "1"
                        for p in (root / "class/power_supply").glob("*")),
                    "Connect the AC adapter first.")
        names = {"Quiet": ["quiet"] if acer else ["quiet", "low-power"],
                 "Balanced": ["balanced"],
                 "Performance": ["balanced-performance"] if acer else
                                ["performance", "balanced-performance"]}
        target = next((key for key in names[value] if key in options), None)
        require(target, "This profile is unavailable.")
        return profile, target

    group = acer_group(root)
    require(group, "Unverified Acer model or Linuwu-Sense interface.")
    if op in ("zones", "effect"):
        require(vendor == "Acer" and model in ("Predator PHN16-71", "Predator PHIN16-71"),
                "Unverified keyboard model.")
        name = "per_zone_mode" if op == "zones" else "four_zone_mode"
        return device / "four_zoned_kb" / name, value
    name = {"fan": "fan_speed", "battery": "battery_limiter", "timeout": "backlight_timeout"}[op]
    return device / group / name, value


def check_restore(root, req, path):
    states = {read(p / "online") for p in (root / "class/power_supply").glob("*")
              if read(p / "type") == "Mains"}
    require(states and states <= {"0", "1"} and ("1" in states) == req["ac"],
            "AC power changed or unknown.")
    require(read(path) == f"{req['cpu']},{req['gpu']}", "Fan targets changed.")


def safe_write(path, value):
    require(path.resolve(strict=True) == path and path.is_relative_to(SYS), "Unsafe device path.")
    original = path.lstat()
    fd = os.open(path, os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022,
                "Unsafe device permissions.")
        require(os.path.samestat(original, os.stat(fd)) and path.resolve(strict=True) == path
                and os.path.samestat(original, path.lstat()), "Device changed before write.")
        data = (value + "\n").encode("ascii")
        require(os.write(fd, data) == len(data), "Incomplete driver write.")
    finally:
        os.close(fd)


def apply(req, root=SYS, writer=safe_write, daemon=None):
    value = validate(req)
    op = req["op"]
    require(op != "service_profile", "Power service required.")
    if op in LIMIT_OPS:
        require(op != "brightness" or not legion(root), "Legion lighting manager detected.")
        entry = _controls(root, read).get(op)
        require(entry, "Hardware control unavailable.")
        path, current, choices = entry
        require(current == req["before"] and value in choices, "Hardware state changed. Refresh first.")
        writer(path, str(value))
        after = _controls(root, read).get(op)
        require(after and after[0] == path, "Cannot verify device after change.")
        if after[1] != value:
            raise Denied(f"Driver reports {after[1]}. Requested setting unconfirmed.")
        return "confirmed"
    path, target = destination(root, "fan" if op == "restore" else op, value)
    if op == "restore":
        check_restore(root, req, path)
    if path is None:
        require(op == "profile" and daemon, "No profile interface.")
        return daemon(target)
    require(path.is_file() and path.resolve(strict=True) == path, "Hardware interface missing.")
    before = read(path)
    if op == "fan":
        require(re.fullmatch(r"(?:[0-9]{1,2}|100),(?:[0-9]{1,2}|100)", before),
                "Fan setting unavailable.")
    if op in ("battery", "timeout"):
        require(before in ("0", "1"), "Driver status unavailable.")
    writer(path, target)
    after = read(path)
    if not after and op in ("zones", "effect"):
        return "submitted"
    if op == "zones":
        status = read(path.with_name("four_zone_mode"))
        if not status:
            return "submitted"
        require(status.startswith("0,"), "The driver still reports a dynamic effect.")
    require(after == target, "The driver did not confirm the setting. Check current readings.")
    return "confirmed"


class Desktop:
    """Pin the user's graphical login, including GNOME user-manager app scopes."""
    def __init__(self, uid):
        # Only Ubuntu's root-managed GI bindings. Never process site .pth files.
        sys.path.append("/usr/lib/python3/dist-packages")
        from gi.repository import Gio, GLib
        self.gio, self.glib = Gio, GLib
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self.uid = uid
        self.user_path = f"/org/freedesktop/login1/user/_{uid}"
        self.path = self.properties(self.user_path, "User")["Display"][1]
        self.peer = select.poll()
        self.last_target = None

    def properties(self, path, kind):
        return self.bus.call_sync(
            "org.freedesktop.login1", path, "org.freedesktop.DBus.Properties", "GetAll",
            self.glib.Variant("(s)", ("org.freedesktop.login1." + kind,)),
            self.glib.VariantType.new("(a{sv})"), self.gio.DBusCallFlags.NONE, 1200, None
        ).unpack()[0]

    def manager(self, req):
        """Pin the active system bus owner and avoid automatic activation."""
        bus, Gio, GLib = self.bus, self.gio, self.glib
        def call(name, path, interface, method, args=None):
            return bus.call_sync(name, path, interface, method, args, None,
                                 Gio.DBusCallFlags.NO_AUTO_START, 700, None).unpack()[0]

        def dbus(method, name=None):
            return call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                        method, GLib.Variant("(s)", (name,)) if name else None)

        names = set(dbus("ListNames"))
        services = [s for s in PPD if s in names]
        units = set()
        if "org.freedesktop.systemd1" in names:
            rows = call("org.freedesktop.systemd1", "/org/freedesktop/systemd1",
                        "org.freedesktop.systemd1.Manager", "ListUnitsByPatterns",
                        GLib.Variant("(asas)", (["active", "activating"], UNITS)))
            units = {row[0] for row in rows}
        external = units.intersection(FAN_UNITS + LIGHT_UNITS)
        units -= external.difference({"asusd.service", "legiond.service"})
        if req["op"] in ("fan", "restore"):
            require(not external.intersection(FAN_UNITS), "External cooling manager active.")
            return None
        if req["op"] in ("timeout", "zones", "effect", "brightness"):
            require(not external.intersection(LIGHT_UNITS), "External lighting manager active.")
            return None
        blocked = units.difference({"power-profiles-daemon.service", "tuned-ppd.service"})
        if services and "tuned-ppd.service" in units:
            blocked.discard("tuned.service")
        if (blocked or (units and not services) or
                {"tuned-ppd.service", "power-profiles-daemon.service"} <= units):
            raise Denied("Conflicting power manager.")
        if req["op"] not in ("profile", "service_profile"):
            return None
        if not services:
            require(req["op"] == "profile", "Power manager unavailable.")
            return None
        owners = {dbus("GetNameOwner", name) for name in services}
        require(len(owners) == 1 and dbus("GetConnectionUnixUser", next(iter(owners))) == 0,
                "Power manager owner changed.")
        owner, name = next(iter(owners)), services[0]
        path = "/" + name.replace(".", "/")
        interface = "org.freedesktop.DBus.Properties"
        props = call(owner, path, interface, "GetAll", GLib.Variant("(s)", (name,)))
        require(not props.get("ActiveProfileHolds") and not props.get("PerformanceInhibited"),
                "Power profile held or inhibited.")
        if req["op"] == "profile":
            require(acer_group(SYS), "Profile provider changed. Refresh first.")
            return None
        target = {"Quiet": "power-saver", "Balanced": "balanced", "Performance": "performance"}[req["mode"]]
        require(props["ActiveProfile"] in ("power-saver", "balanced", "performance")
                and any(p["Profile"] == target for p in props["Profiles"]), "Profile unavailable.")
        require(dbus("GetNameOwner", name) == owner and self.active(), "Session or owner changed.")
        bus.call_sync(owner, path, interface, "Set",
                      GLib.Variant("(ssv)", (name, "ActiveProfile", GLib.Variant("s", target))),
                      None, Gio.DBusCallFlags.NO_AUTO_START, 1200, None)
        actual = call(owner, path, interface, "Get", GLib.Variant("(ss)", (name, "ActiveProfile")))
        require(actual == target, "Profile not confirmed.")
        return "confirmed"

    def dispatch(self, req):
        validate(req)
        if req["op"] == "service_profile":
            require(not restricted_profiles(SYS, read), "Unverified platform mode mapping.")
            brand = " ".join(read(SYS / "class/dmi/id" / f) for f in ("sys_vendor", "product_name"))
            require(brand.strip() and not os.path.lexists(SYS / DEVICE)
                    and not re.search(r"acer|predator|\bnitro\b", brand, re.I))
        if req["op"] == "restore":
            require(self.last_target == (req["cpu"], req["gpu"]), "No matching change in this session.")
        if req["op"] in ("profile", "service_profile", "battery", "fan", "restore",
                         "timeout", "zones", "effect", *LIMIT_OPS):
            try:
                status = self.manager(req)
            except (self.glib.Error, TypeError, KeyError, IndexError, AttributeError):
                raise Denied("Cannot verify power managers.") from None
            if req["op"] == "service_profile":
                require(status == "confirmed")
                return status
            require(self.active(), "Desktop no longer active.")

        def write(path, value):
            require(self.active(), "Hardware session ended.")
            if req["op"] == "restore":
                check_restore(SYS, req, path)
            safe_write(path, value)

        if req["op"] in ("profile", "restore", "fan"):
            self.last_target = None
        result = apply(req, writer=write)
        if req["op"] == "fan" and result == "confirmed":
            self.last_target = (req["cpu"], req["gpu"])
        return result

    def active(self):
        if hasattr(self, "user_path"):
            if self.path != self.properties(self.user_path, "User")["Display"][1]:
                return False
        p = self.properties(self.path, "Session")
        if hasattr(self, "peer") and self.peer.poll(0):
            return False
        return (p["User"][0] == self.uid and p["Type"] in ("wayland", "x11")
                and p["Class"] == "user" and p["Active"] and p["State"] == "active"
                and p["Seat"][0] and not (p["LockedHint"] or p["Remote"] or p["IdleHint"]))


def serve(read_fd, write_fd, parent_fd, permitted, execute=apply, *, numbered=False):
    """The installed helper requires monotonically numbered, serial requests."""
    poll = select.poll()
    poll.register(parent_fd, select.POLLIN)
    poll.register(read_fd, select.POLLIN)
    poll.register(write_fd, 0)
    os.set_blocking(write_fd, False)

    serial = 0

    def send(response):
        if numbered and serial:
            response = dict(response, id=serial)
        data = json.dumps(response, separators=(",", ":")).encode("ascii") + b"\n"
        require(len(data) <= MAX_FRAME and os.write(write_fd, data) == len(data))

    require(permitted(), "Unlock the active local desktop first.")
    send({"ready": 1})
    frame = bytearray()
    last = checked = refill = time.clock_gettime(time.CLOCK_BOOTTIME)
    credits = 10
    started = None
    while True:
        events = dict(poll.poll(2000))
        now = time.clock_gettime(time.CLOCK_BOOTTIME)
        if (parent_fd in events or write_fd in events or now - last > 6
                or events.get(read_fd, 0) & (select.POLLHUP | select.POLLERR | select.POLLNVAL)
                or (started is not None and now - started >= 2)
                or (now - checked >= 2 and not permitted())):
            return
        last = now
        if now - checked >= 2:
            checked = now
        if read_fd not in events:
            continue
        chunk = os.read(read_fd, MAX_FRAME + 1)
        if not chunk:
            return
        if not frame:
            started = now
        frame.extend(chunk)
        if len(frame) > MAX_FRAME or b"\n" in frame[:-1]:
            send({"error": "Invalid request size or framing."})
            return
        if frame.endswith(b"\n"):
            try:
                credits = min(10, credits + 2 * (now - refill))
                refill = now
                serial += 1
                if credits < 1:
                    send({"error": "Too many requests. Controls locked."})
                    return
                credits -= 1
                request = decode(frame[:-1], serial if numbered else None)
                if not permitted() or poll.poll(0):
                    return
                status = execute(request)
                require(status in ("submitted", "confirmed"), "Invalid operation result.")
                send({"status": status})
            except Denied as exc:
                send({"error": str(exc)})
            except OSError:
                send({"error": "Driver rejected the change or the interface disappeared."})
            frame.clear()
            started = None


def trusted_install(path):
    for item in [path, *path.parents]:
        info = item.lstat()
        if info.st_uid or info.st_mode & 0o022 or stat.S_ISLNK(info.st_mode):
            return False
    info = path.lstat()
    return (stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o755
            and info.st_uid == info.st_gid == 0 and info.st_nlink == 1)


def check_pipes(uid):
    ends = []
    for fd, access in ((0, os.O_RDONLY), (1, os.O_WRONLY)):
        st = os.fstat(fd)
        require(stat.S_ISFIFO(st.st_mode) and st.st_uid == uid and
                fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE == access and
                re.fullmatch(r"pipe:\[[0-9]+\]", os.readlink(f"/proc/self/fd/{fd}")))
        ends.append(st)
    require(not os.path.samestat(*ends))


def main():
    require(os.getuid() == os.geteuid() == 0 and sys.flags.isolated and sys.flags.no_site)
    require(sys.argv == [str(EXEC)] and trusted_install(EXEC))
    uid = int(os.environ.get("PKEXEC_UID", "0"))
    os.environ.clear()
    os.environ.update(PATH="/usr/bin:/bin", LANG="C.UTF-8")
    parent = os.getppid()
    require(uid > 0 and parent > 1)
    os.chdir("/")
    os.umask(0o077)
    check_pipes(uid)
    # Discard any inherited stderr or supplementary descriptors before GI loads.
    with open(os.devnull, "wb") as sink:
        os.dup2(sink.fileno(), 2)
    for name in os.listdir("/proc/self/fd"):
        if int(name) > 2:
            try:
                os.close(int(name))
            except OSError:
                # The directory iterator's own descriptor is already closed.
                require(not os.path.lexists("/proc/self/fd/" + name))
    fd = os.pidfd_open(parent)
    require(Path(f"/proc/{parent}").stat().st_uid == uid and os.getppid() == parent)
    desktop = Desktop(uid)
    desktop.peer.register(fd, select.POLLIN)
    for pipe in (0, 1):
        desktop.peer.register(pipe, 0)  # HUP, ERR and NVAL are always reported.
    serve(0, 1, fd, desktop.active, desktop.dispatch, numbered=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit(77)
