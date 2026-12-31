"""One PolicyKit child per unlock, with bounded private replies."""
from pathlib import Path
from threading import Thread
import json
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


def installed():
    try:
        return (trusted(HELPER, 0o755) and trusted(POLICY, 0o644)
                and HELPER.read_bytes() == (ROOT / "helper/control.py").read_bytes()
                and POLICY.read_bytes() == (ROOT / "helper" / POLICY.name).read_bytes())
    except OSError:
        return False


def failure(code):
    return {126: "Authentication cancelled. Monitoring continues.",
            127: "Authentication denied. Check the desktop PolicyKit agent.",
            77: "Session unavailable. Unlock your active local desktop and try again."}.get(
                code, "Hardware session ended. Unlock again to make changes.")


class Session:
    def __init__(self, changed):
        self.changed = changed
        self.child = None
        self.unlocked = False
        self.pending = None
        self.timer = 0

    def start(self):
        if self.child:
            return
        if not installed():
            self.changed("Helper missing or outdated. See Settings for setup.")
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
        self.timer = GLib.timeout_add_seconds(120, self.timeout)
        Thread(target=self.listen, args=(self.child,), daemon=True).start()

    def listen(self, child):
        try:
            while line := child.stdout.readline(513):
                if len(line) > 512 or not line.endswith(b"\n"):
                    break
                GLib.idle_add(self.receive, child, json.loads(line))
        except (OSError, ValueError):
            pass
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
        if not self.unlocked and message == {"ready": 1}:
            self.unlocked = True
            self.changed("")
        elif self.pending and isinstance(message, dict):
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
        frame = json.dumps(payload, separators=(",", ":")).encode("ascii") + b"\n"
        if len(frame) > 512:
            callback("", "Request too large.")
            return
        self.pending = callback
        try:
            self.child.stdin.write(frame)
            self.child.stdin.flush()
            self.timer = GLib.timeout_add_seconds(8, self.timeout)
        except OSError:
            self.close("Session disconnected. Check hardware readback.")

    def timeout(self):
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
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if child:
            try:
                child.stdin.close()
            except OSError:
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
