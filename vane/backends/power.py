"""Choose one authoritative system profile interface without activating services."""
from dataclasses import dataclass
from gi.repository import Gio, GLib

PPD = ("org.freedesktop.UPower.PowerProfiles", "net.hadess.PowerProfiles")
FAN_UNITS = ("fancontrol.service", "nbfc_service.service", "coolercontrold.service",
             "thinkfan.service", "legiond.service", "asusd.service")
LIGHT_UNITS = ("openrgb.service", "openrgb-server.service", "asusd.service", "legiond.service")
UNITS = FAN_UNITS + LIGHT_UNITS + ("tlp.service", "auto-cpufreq.service", "asusd.service", "legiond.service",
         "tuned.service", "tuned-ppd.service", "power-profiles-daemon.service")
LABELS = {"power-saver": "Quiet", "balanced": "Balanced", "performance": "Performance"}


@dataclass(frozen=True)
class Managers:
    names: tuple = ()
    problem: str = ""
    profiles: tuple = ()
    active: str = ""


def discover(bus=None):
    def call(name, path, interface, method, args=None):
        return bus.call_sync(name, path, interface, method, args, None,
                             Gio.DBusCallFlags.NO_AUTO_START, 700, None).unpack()[0]

    def dbus(method, name=None):
        return call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                    method, GLib.Variant("(s)", (name,)) if name else None)

    try:
        if bus is None:
            bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        names = set(dbus("ListNames"))
        services = [s for s in PPD if s in names]
        units = set()
        if "org.freedesktop.systemd1" in names:
            rows = call("org.freedesktop.systemd1", "/org/freedesktop/systemd1",
                        "org.freedesktop.systemd1.Manager", "ListUnitsByPatterns",
                        GLib.Variant("(asas)", (["active", "activating"], UNITS)))
            units = {row[0] for row in rows}
        providers = tuple(services) + tuple(sorted(units))
        external = units.intersection(FAN_UNITS + LIGHT_UNITS)
        units -= external.difference({"asusd.service", "legiond.service"})
        blocked = units.difference({"power-profiles-daemon.service", "tuned-ppd.service"})
        if services and "tuned-ppd.service" in units:
            blocked.discard("tuned.service")
        if (blocked or (units and not services) or
                {"tuned-ppd.service", "power-profiles-daemon.service"} <= units):
            return Managers(providers, "Conflicting power manager. Profile changes disabled.")
        if not services:
            return Managers(providers)
        owners = {dbus("GetNameOwner", name) for name in services}
        if len(owners) != 1 or dbus("GetConnectionUnixUser", next(iter(owners))) != 0:
            return Managers(providers, "Unverified power service owner")
        name = services[0]
        props = call(next(iter(owners)), "/" + name.replace(".", "/"),
                     "org.freedesktop.DBus.Properties", "GetAll", GLib.Variant("(s)", (name,)))
        choices = tuple(p["Profile"] for p in props["Profiles"] if p["Profile"] in LABELS)
        if props.get("ActiveProfileHolds") or props.get("PerformanceInhibited"):
            return Managers(providers, "A power profile is held or inhibited")
        if props["ActiveProfile"] not in choices:
            return Managers(providers, "Unknown power profile")
        return Managers(providers, "", choices, props["ActiveProfile"])
    except (GLib.Error, TypeError, KeyError, AttributeError, IndexError, ValueError):
        return Managers(problem="Power managers could not be checked. Profiles locked.")


def select(managers, acer, modes, current):
    if managers.problem:
        return {}, current, "locked"
    if not acer and managers.profiles:
        return {LABELS[name]: name for name in managers.profiles}, managers.active, "service"
    # Only the Acer interface exposes balanced-performance without selecting Turbo.
    return modes, current, "platform"
