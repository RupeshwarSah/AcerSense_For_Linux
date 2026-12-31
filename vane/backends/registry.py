"""Static backend registry. One provider per capability. Never imports plug-ins."""
from dataclasses import dataclass, field
import platform
from pathlib import Path

from . import acer


@dataclass(frozen=True)
class Capability:
    feature: str
    provider: str
    access: str = "monitor"
    detail: str = ""


@dataclass
class Report:
    vendor: str
    model: str
    board: str
    kernel: str
    driver: str
    revision: str
    group: str | None
    issues: list = field(default_factory=list)
    capabilities: dict = field(default_factory=dict)
    drivers: tuple = ()
    services: tuple = ()
    extras: dict = field(default_factory=dict)

    conflicted: set = field(default_factory=set)

    def add(self, feature, provider, access="monitor", detail=""):
        if feature in self.conflicted:
            return
        if feature in self.capabilities:
            self.conflicted.add(feature)
            self.issues.append(f"{feature} has conflicting providers")
            self.capabilities.pop(feature)
            return
        self.capabilities[feature] = Capability(feature, provider, access, detail)

    def permits(self, op):
        cap = self.capabilities.get(op)
        return bool(cap and cap.access == "control")

    def summary(self):
        return "\n".join([f"{self.vendor}  ·  {self.model}  ·  Linux {self.kernel}",
                          f"{self.driver}  ·  {self.revision or 'Revision unavailable'}",
                          *[f"Service  ·  {s}" for s in self.services],
                          *[f"{key.capitalize()}  ·  {c.provider}  ·  {c.access}"
                            for key, c in self.capabilities.items()], *self.issues])


def discover(root, read):
    device, dmi = root / acer.DEVICE, root / "class/dmi/id"
    vendor, model = read(dmi / "sys_vendor"), read(dmi / "product_name")
    try:
        mod = (device / "driver/module").resolve(strict=True)
    except (OSError, RuntimeError):
        mod = None
    group, issue = acer.identify(root, read)
    info = Report(vendor or "Unknown", model or "Linux laptop", read(dmi / "board_name"),
                  platform.release(), mod.name if mod else "Generic Linux",
                  (read(mod / "version") or read(mod / "srcversion")) if mod else "", group)
    info.drivers = tuple(m.name for m in (root / "module").glob("*") if m.name in
                         ("acer_wmi", "linuwu_sense", "coretemp", "k10temp", "nvidia",
                          "amdgpu", "i915", "xe", "nouveau"))
    if issue and (vendor == "Acer" or device.exists()):
        info.issues.append(issue)
    if any((root / "class/hwmon").glob("hwmon*/temp*_input")):
        info.add("temperatures", "Linux hwmon")
    if any((root / "class/hwmon").glob("hwmon*/fan*_input")):
        info.add("rpm", "Acer WMI" if mod else "Linux hwmon")
    if any((root / "class/power_supply").glob("*/capacity")):
        info.add("charge", "Linux power supply")
    if any((root / "class/drm").glob("card[0-9]*")):
        info.add("graphics", "Linux DRM")
    if any((root / "class/leds").glob("*kbd_backlight*")):
        info.add("backlight", "Linux LEDs")
    if group:
        for op, name in (("fan", "fan_speed"), ("battery", "battery_limiter"),
                         ("timeout", "backlight_timeout")):
            path = device / group / name
            if path.is_file() and path.resolve() == path:
                info.add(op, group, "control")
            else:
                info.issues.append(f"No {name} interface")
        if model in ("Predator PHN16-71", "Predator PHIN16-71"):
            for op, name in (("effect", "four_zone_mode"), ("zones", "per_zone_mode")):
                path = device / "four_zoned_kb" / name
                if path.is_file() and path.resolve() == path:
                    info.add(op, "Linuwu-Sense RGB", "control")
        if not info.permits("zones"):
            info.issues.append("No verified four-zone controls")
    return info
