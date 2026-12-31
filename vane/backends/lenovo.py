"""Identify Lenovo platform bindings. Only the shared class backends can offer controls."""

THINK = "https://docs.kernel.org/admin-guide/laptops/thinkpad-acpi.html"
IDEA = "https://github.com/torvalds/linux/blob/v7.0/drivers/platform/x86/lenovo/ideapad-laptop.c"
PROFILE = "https://docs.kernel.org/userspace-api/sysfs-platform_profile.html"

# Platform device, platform driver, optional loadable module.
BINDINGS = (
    ("thinkpad_acpi", "thinkpad_acpi", "thinkpad_acpi"),
    ("thinkpad_hwmon", "thinkpad_hwmon", "thinkpad_acpi"),
    ("VPC2004:00", "ideapad_acpi", "ideapad_laptop"),
    ("legion", "legion", "legion_laptop"),
    ("PNP0C09:00", "legion", "legion_laptop"),
)


def _bound(root, read, device, driver, module):
    entry = root / "devices/platform" / device
    expected = root / "bus/platform/drivers" / driver
    link = entry / "driver"
    try:
        if (entry.resolve(strict=True) != entry or not link.is_symlink()
                or link.resolve(strict=True) != expected):
            return False
        owner = expected / "module"
        if not owner.is_symlink():
            # A built-in driver can lack a module link. This is informational.
            return not owner.exists()
        mod = root / "module" / module
        return owner.resolve(strict=True) == mod and read(mod / "initstate") == "live"
    except (OSError, RuntimeError):
        return False


def probe(root, read, vendor, model):
    if vendor.casefold() != "lenovo":
        return None
    drivers = tuple(dict.fromkeys(driver for device, driver, module in BINDINGS
                                  if _bound(root, read, device, driver, module)))
    # Lenovo often exposes a machine type in product_name. Use only known
    # family words from product_version, never export the raw value.
    product = (model + " " + read(root / "class/dmi/id/product_version")).casefold()
    series = next((s for s in ("ThinkPad", "Legion", "IdeaPad", "Yoga", "LOQ")
                   if s.casefold() in product), "")
    family = ("Lenovo " + series).strip()
    notes = ["Fan RPM only where exposed. Cooling stays under firmware or external control."]
    blocked = []
    guide = (PROFILE, "Linux platform profile guide")
    if "thinkpad_acpi" in drivers:
        guide = (THINK, "ThinkPad ACPI driver guide")
        notes.append("ThinkPad charge thresholds require a verified single battery.")
    if "ideapad_acpi" in drivers:
        guide = (IDEA, "Linux IdeaPad driver and charging support")
        notes.append("Conservation requires the driver’s Standard and Long_Life choices.")
    if "thinkpad_acpi" in drivers and "ideapad_acpi" in drivers:
        blocked.extend(("start", "end", "conservation"))
        notes.append("Ambiguous battery driver binding. Charging controls disabled.")
    if "legion" in drivers or (root / "module/legion_laptop").is_dir():
        blocked.extend(("profile", "brightness"))
        notes.append("Legion module detected. Leave profiles and lighting to its own utility.")
    if not drivers:
        notes.append("No recognized Lenovo driver binding. Using standard Linux interfaces.")
    return dict(family=family, drivers=drivers, notes=tuple(notes), guide=guide, block=tuple(blocked))
