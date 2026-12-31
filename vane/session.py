"""One PolicyKit child per unlock, with bounded private replies."""
from pathlib import Path
from threading import Event, Thread
import hashlib
import json
import os
import re
import stat
import subprocess
from gi.repository import GLib

ROOT = Path(__file__).resolve().parent.parent
HELPER = Path("/usr/libexec/vane-helper")
POLICY = Path("/usr/share/polkit-1/actions/dev.vane.Vane.policy")


def trusted(path, mode):
    for item in [path, *path.parents]:
        info = item.lstat()
        if info.st_uid or info.st_mode & 0o022 or stat.S_ISLNK(info.st_mode):
            return False
    st = path.lstat()
    return (stat.S_ISREG(st.st_mode) and not st.st_gid and st.st_nlink == 1
            and stat.S_IMODE(st.st_mode) == mode)


V1 = "c01565577cc696943492327887496c1a1ca14247106c6ba4a400df63c17d6f28"
POLICY_HASH = "35cb822948897374175421634e5e867e0e52f771570352cfbdd43e6fa918fe34"


def legacy_ready(payload=None):
    from . import hardware
    from .backends.acer import local_v1_compatible
    if not local_v1_compatible(hardware.SYS, hardware.read):
        return False
    from .backends import power
    # Retain the complete original hardware gate. A manager hold affects
    # profiles only, and the requested operation still needs fresh clearance.
    managers = power.discover() if payload is not None else power.Managers()
    state = hardware.inspect_system(managers=power.Managers())
    operations = {"fan", "battery", "profile", "timeout", "zones", "effect"}
    if not all(state.report.permits(op) for op in operations):
        return False
    base = hardware.SYS / hardware.ACER / "predator_sense"
    if hardware.read(base / "backlight_timeout") not in ("0", "1"):
        return False
    if payload is None:
        return True
    op = payload.get("op")
    if type(op) is not str or op not in operations:
        return False
    if managers.problem == "A power profile is held or inhibited" and op != "profile":
        managers = power.Managers(names=managers.names)
    fresh = hardware.inspect_system(managers=managers)
    return fresh.report.permits(op) and (op != "profile" or not fresh.blocked(payload.get("mode")))


def installation(payload=None):
    try:
        if not (trusted(HELPER, 0o755) and trusted(POLICY, 0o644)
                and hashlib.sha256(POLICY.read_bytes()).hexdigest() == POLICY_HASH):
            return None
        data = HELPER.read_bytes()
        if hashlib.sha256(data).hexdigest() == V1:
            return "legacy" if legacy_ready(payload) else None
        if data == (ROOT / "helper/control.py").read_bytes():
            return "current"
    except (OSError, RuntimeError, ValueError, TypeError):
        pass
    return None


def installed():
    return bool(installation())


def failure(code):
    return {126: "Authentication cancelled. Monitoring continues.",
            127: "Authentication denied. Check the desktop PolicyKit agent.",
            77: "Session unavailable. Unlock your active local desktop and try again."}.get(
                code, "Hardware session ended. Unlock again to make changes.")


def reply(line):
    """Parse one complete bounded reply, preserving duplicate-key detection."""
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate response key")
        return result

    if (type(line) is not bytes or not 1 < len(line) <= 512 or not line.endswith(b"\n")
            or b"\n" in line[:-1] or b"\r" in line):
        raise ValueError("Invalid response frame")
    message = json.loads(line.decode("ascii"), object_pairs_hook=unique)
    if not valid_reply(message):
        raise ValueError("Invalid response fields")
    return message


def valid_reply(message):
    if type(message) is not dict:
        return False
    if "ready" in message:
        return message.keys() == {"ready"} and type(message["ready"]) is int and message["ready"] == 1
    if "id" in message and (type(message["id"]) is not int or not 0 < message["id"] < 2**63):
        return False
    fields = message.keys() - {"id"}
    if fields == {"status"}:
        return message["status"] in ("confirmed", "submitted")
    return (fields == {"error"} and type(message["error"]) is str
            and bool(re.fullmatch(r"[ -~]{1,240}", message["error"])))


REQUEST_FIELDS = {
    "restore": {"cpu", "gpu", "ac"},
    "fan": {"cpu", "gpu", "confirmed"}, "profile": {"mode"}, "service_profile": {"mode"},
    "battery": {"enabled"}, "timeout": {"enabled"}, "zones": {"brightness", "colors"},
    "effect": {"values"}, **dict.fromkeys(("brightness", "start", "end", "charge_type",
                                          "conservation"), {"index", "before", "value"}),
}


class Session:
    def __init__(self, changed):
        self.changed = changed
        self.child = None
        self.generation = None
        self.unlocked = False
        self.pending = None
        self.timer = 0
        self.serial = 0
        self.operation = None

    def start(self):
        if self.child:
            return
        if not installed():
            self.changed("Helper missing or outdated. See Settings for setup.")
            return
        self.serial = 0
        self.generation = installation()
        if not self.generation:
            self.changed("Hardware configuration changed. Refresh and try again.")
            return
        try:
            self.child = subprocess.Popen(
                ["/usr/bin/pkexec", "--disable-internal-agent", str(HELPER)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                close_fds=True, cwd="/", env={"PATH": "/usr/bin:/bin"})
        except OSError:
            self.changed("Cannot start PolicyKit. Check pkexec and the installed helper.")
            return
        self.changed("")
        self.timer = GLib.timeout_add_seconds(120, self.timeout, self.child, self.serial)
        Thread(target=self.listen, args=(self.child,), daemon=True).start()

    def listen(self, child):
        # Both reviewed helpers send a whole reply in a single pipe write.
        # Reject batched frames and bound the number of queued GTK callbacks.
        def deliver(message, done):
            try:
                self.receive(child, message)
            finally:
                done.set()

        try:
            while line := os.read(child.stdout.fileno(), 513):
                done = Event()
                GLib.idle_add(deliver, reply(line), done)
                if not done.wait(8) or self.child is not child:
                    break
        except (OSError, ValueError, RecursionError):
            GLib.idle_add(self.disconnected, child, None)
        finally:
            child.stdout.close()
            try:
                code = child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                code = None
            GLib.idle_add(self.disconnected, child, code)
            if code is None:
                child.wait()

    def disconnected(self, child, code):
        if child is self.child:
            self.close(failure(code))

    def receive(self, child, message):
        if child is not self.child:
            return
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if not valid_reply(message):
            self.close("Invalid reply. Hardware controls locked.")
            return
        if not self.unlocked and message == {"ready": 1}:
            if self.generation and installation() != self.generation:
                self.close("Hardware verification failed.")
                return
            self.unlocked = True
            self.changed("")
        elif self.pending and "ready" not in message:
            expected = self.serial if self.generation == "current" else None
            if (message.get("id") != expected or
                    (message.get("status") == "submitted" and self.operation not in ("zones", "effect"))):
                self.close("Unexpected response. Check current readings before retrying.")
                return
            callback, self.pending = self.pending, None
            status = message.get("status")
            if status in ("submitted", "confirmed"):
                callback(status, "")
            else:
                callback("", message.get("error", "Invalid driver response."))
        else:
            self.close("Unexpected reply. Hardware controls locked.")

    def request(self, payload, callback):
        if not self.unlocked or self.pending:
            callback("", "Unlock the controls and wait for pending changes to finish.")
            return
        if type(payload) is not dict or type(payload.get("op")) is not str:
            callback("", "Invalid hardware request.")
            return
        if self.generation and installation(payload) != self.generation:
            self.close("Hardware configuration changed. Controls locked.")
            callback("", "Check the driver and unlock again.")
            return
        op = payload["op"]
        if op not in REQUEST_FIELDS or payload.keys() - {"op"} != REQUEST_FIELDS[op]:
            callback("", "Invalid hardware request.")
            return
        number = self.serial + 1
        wire = dict(payload, id=number) if self.generation == "current" else payload
        try:
            frame = json.dumps(wire, separators=(",", ":"), allow_nan=False).encode("ascii") + b"\n"
        except (TypeError, ValueError, RecursionError):
            callback("", "Invalid hardware request.")
            return
        if len(frame) > 512:
            callback("", "Request too large.")
            return
        self.serial = number
        self.operation = op
        self.pending = callback
        try:
            count = self.child.stdin.write(frame)
            if type(count) is int and count != len(frame):
                raise OSError("Incomplete request")
            self.child.stdin.flush()
            self.timer = GLib.timeout_add_seconds(8, self.timeout, self.child, self.serial)
        except (OSError, ValueError):
            self.close("Session disconnected. Check hardware readback.")

    def timeout(self, child=None, serial=None):
        if child is not None and (child is not self.child or serial != self.serial
                                  or (self.unlocked and not self.pending)):
            return False
        self.timer = 0
        self.close("Session timed out. Check current readings before retrying.")
        return False

    def close(self, reason=""):
        child, self.child = self.child, None
        if child and not self.unlocked:
            try:
                child.terminate()
            except OSError:
                pass
        self.unlocked = False
        self.generation = None
        self.operation = None
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if child:
            try:
                child.stdin.close()
            except (OSError, ValueError):
                pass
        callback, self.pending = self.pending, None
        if callback:
            callback("", reason or "Controls locked. Check current settings.")
        self.changed(reason)


class DesktopWatch:
    """Close on desktop events in addition to the helper's own watchdog."""
    def __init__(self, lock, resume):
        from gi.repository import Gio
        self.subscriptions = []

        def listen(kind, name, interface, member, callback):
            try:
                bus = Gio.bus_get_sync(kind)
                ident = bus.signal_subscribe(name, interface, member, None, None,
                                             Gio.DBusSignalFlags.NONE, callback)
                self.subscriptions.append((bus, ident))
            except GLib.Error:
                pass

        def event(bus, sender, path, iface, member, params):
            if member == "PropertiesChanged":
                target, props, _ = params.unpack()
                if target != "org.freedesktop.login1.Session":
                    return
                if not (props.get("LockedHint") or props.get("IdleHint") or
                        props.get("Active") is False):
                    return
            if member in ("PrepareForSleep", "ActiveChanged") and not params.unpack()[0]:
                resume()
                return
            lock()

        for iface, name in (("Manager", "PrepareForSleep"), ("Session", "Lock")):
            listen(Gio.BusType.SYSTEM, "org.freedesktop.login1",
                   "org.freedesktop.login1." + iface, name, event)
        listen(Gio.BusType.SYSTEM, "org.freedesktop.login1", "org.freedesktop.DBus.Properties",
               "PropertiesChanged", event)
        listen(Gio.BusType.SESSION, "org.gnome.ScreenSaver", "org.gnome.ScreenSaver",
               "ActiveChanged", event)

    def stop(self):
        for bus, ident in self.subscriptions:
            bus.signal_unsubscribe(ident)
