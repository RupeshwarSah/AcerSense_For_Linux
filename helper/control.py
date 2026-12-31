#!/usr/bin/python3 -ISB
"""Root-owned standalone program. No imports from Vane or user site packages."""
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


def decode(frame):
    require(0 < len(frame) <= MAX_FRAME)
    try:
        request = json.loads(frame.decode("ascii"), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise Denied("Malformed request.") from None
    require(type(request) is dict and type(request.get("op")) is str)
    return request


def integer(n, maximum):
    return type(n) is int and 0 <= n <= maximum


def validate(req):
    """Convert a single typed operation into a canonical driver value."""
    op = req.get("op")
    if op == "fan":
        require(req.keys() == {"op", "cpu", "gpu", "confirmed"})
        a, b = req["cpu"], req["gpu"]
        require(integer(a, 100) and integer(b, 100) and type(req["confirmed"]) is bool)
        require(req["confirmed"] or not (0 < a < 40 or 0 < b < 40),
                "Confirm low fixed fan speeds before applying.")
        return f"{a},{b}"
    if op == "profile":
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


def destination(root, op, value):
    device = root / DEVICE
    model = read(root / "class/dmi/id/product_name")
    vendor = read(root / "class/dmi/id/sys_vendor")
    if op == "profile":
        profile = root / "firmware/acpi/platform_profile"
        options = read(profile.with_name("platform_profile_choices")).split()
        acer = os.path.lexists(device) or re.search(r"acer|predator|\bnitro\b", vendor + " " + model, re.I)
        if acer:
            require(acer_group(root) and acer_profile_provider(root),
                    "Unverified Acer profile provider or hardware.")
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


def safe_write(path, value):
    require(path.resolve(strict=True) == path and path.is_relative_to(SYS), "Unsafe device path.")
    fd = os.open(path, os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022,
                "Unsafe device permissions.")
        data = (value + "\n").encode("ascii")
        require(os.write(fd, data) == len(data), "Incomplete driver write.")
    finally:
        os.close(fd)


def apply(req, root=SYS, writer=safe_write, daemon=None):
    value = validate(req)
    op = req["op"]
    path, target = destination(root, op, value)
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
        self.path = self.properties(f"/org/freedesktop/login1/user/_{uid}", "User")["Display"][1]

    def properties(self, path, kind):
        return self.bus.call_sync(
            "org.freedesktop.login1", path, "org.freedesktop.DBus.Properties", "GetAll",
            self.glib.Variant("(s)", ("org.freedesktop.login1." + kind,)),
            self.glib.VariantType.new("(a{sv})"), self.gio.DBusCallFlags.NONE, 1200, None
        ).unpack()[0]

    def power_profile(self, target):
        """Fixed system-bus property, only on non-Acer systems without ACPI profiles."""
        require(target in ("power-saver", "balanced", "performance"))
        for interface in ("org.freedesktop.UPower.PowerProfiles", "net.hadess.PowerProfiles"):
            def call(method, args):
                return self.bus.call_sync(
                    interface, "/" + interface.replace(".", "/"),
                    "org.freedesktop.DBus.Properties", method, args, None,
                    self.gio.DBusCallFlags.NONE, 1200, None).unpack()

            def get(key):
                return call("Get", self.glib.Variant("(ss)", (interface, key)))[0]

            try:
                profiles = get("Profiles")
            except self.glib.Error:
                continue
            require(any(p["Profile"] == target for p in profiles), "Profile unavailable.")
            require(self.active(), "Desktop no longer active.")
            try:
                call("Set", self.glib.Variant("(ssv)", (interface, "ActiveProfile",
                                                       self.glib.Variant("s", target))))
                require(get("ActiveProfile") == target, "Profile not confirmed.")
            except self.glib.Error:
                raise Denied("Power service rejected the change.") from None
            return "confirmed"
        raise Denied("Power service unavailable.")

    def active(self):
        p = self.properties(self.path, "Session")
        return (p["User"][0] == self.uid and p["Type"] in ("wayland", "x11")
                and p["Class"] == "user" and p["Active"] and p["State"] == "active"
                and p["Seat"][0] and not (p["LockedHint"] or p["Remote"] or p["IdleHint"]))


def serve(read_fd, write_fd, parent_fd, permitted, execute=apply):
    poll = select.poll()
    poll.register(parent_fd, select.POLLIN)
    poll.register(read_fd, select.POLLIN)
    poll.register(write_fd, 0)
    os.set_blocking(write_fd, False)

    def send(response):
        data = json.dumps(response, separators=(",", ":")).encode("ascii") + b"\n"
        require(len(data) <= MAX_FRAME and os.write(write_fd, data) == len(data))

    require(permitted(), "Unlock the active local desktop first.")
    send({"ready": 1})
    frame = bytearray()
    last = time.clock_gettime(time.CLOCK_BOOTTIME)
    while True:
        events = dict(poll.poll(2000))
        now = time.clock_gettime(time.CLOCK_BOOTTIME)
        if (parent_fd in events or write_fd in events or now - last > 6
                or events.get(read_fd, 0) & (select.POLLHUP | select.POLLERR | select.POLLNVAL)
                or not permitted()):
            return
        last = now
        if read_fd not in events:
            continue
        chunk = os.read(read_fd, MAX_FRAME + 1)
        if not chunk:
            return
        frame.extend(chunk)
        if len(frame) > MAX_FRAME or b"\n" in frame[:-1]:
            send({"error": "Invalid request size or framing."})
            return
        if frame.endswith(b"\n"):
            try:
                request = decode(frame[:-1])
                status = execute(request)
                send({"status": status})
            except Denied as exc:
                send({"error": str(exc)})
            except OSError:
                send({"error": "Driver rejected the change or the interface disappeared."})
            frame.clear()


def trusted_install(path):
    for item in [path, *path.parents]:
        info = item.lstat()
        if info.st_uid or info.st_mode & 0o022 or stat.S_ISLNK(info.st_mode):
            return False
    return path.is_file()


def main():
    require(os.getuid() == os.geteuid() == 0 and sys.flags.isolated and sys.flags.no_site)
    require(sys.argv == [str(EXEC)] and trusted_install(EXEC))
    uid = int(os.environ.get("PKEXEC_UID", "0"))
    os.environ.clear()
    os.environ.update(PATH="/usr/bin:/bin", LANG="C.UTF-8")
    parent = os.getppid()
    require(uid > 0 and parent > 1)
    fd = os.pidfd_open(parent)
    require(Path(f"/proc/{parent}").stat().st_uid == uid and os.getppid() == parent)
    for pipe in (0, 1):
        require(stat.S_ISFIFO(os.fstat(pipe).st_mode) and
                re.fullmatch(r"pipe:\[[0-9]+\]", os.readlink(f"/proc/self/fd/{pipe}")))
    desktop = Desktop(uid)
    serve(0, 1, fd, desktop.active, lambda req: apply(req, daemon=desktop.power_profile))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit(77)
