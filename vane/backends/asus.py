"""ASUS laptop diagnostics. Only the shared class backends can enable controls."""

GUIDE = ("https://opengamingcollective.github.io/asusctl/introduction.html",
         "ASUS Linux distribution and setup guides")
VENDORS = {"asustek computer inc.", "asustek computer inc", "asus"}


def _linked(path, expected):
    try:
        return path.is_symlink() and path.resolve(strict=True) == expected
    except (OSError, RuntimeError):
        return False


def probe(root, read, vendor, model):
    if vendor.strip().casefold() not in VENDORS:
        return None
    family = next((s for s in ("Zephyrus", "TUF", "ROG", "VivoBook", "Zenbook")
                   if s.lower() in model.lower()), "")
    device = root / "devices/platform/asus-nb-wmi"
    driver = root / "bus/platform/drivers/asus-nb-wmi"
    bound = _linked(device / "driver", driver)
    drivers = ("asus-nb-wmi",) if bound else ()
    notes = []
    block = []
    if not bound:
        notes.append("No bound asus-nb-wmi driver. Only independent Linux interfaces are available.")
    else:
        if _linked(driver / "module", root / "module/asus_nb_wmi"):
            version = read(driver / "module/version") or read(driver / "module/srcversion")
            if version and len(version) <= 40 and all(c in "0123456789aAbBcCdDeEfF.-" for c in version):
                notes.append("ASUS notebook module revision " + version)
        led = root / "class/leds/asus::kbd_backlight"
        if (led / "brightness").is_file() and _linked(led / "device", device):
            notes.append("ASUS keyboard LED detected. Brightness depends on the Linux LED checks.")
        if any((device / "hwmon").glob("hwmon*/fan*_input")):
            notes.append("ASUS fan tachometers detected. Fan curves remain firmware managed.")
        if any((root / "class/platform-profile").glob("platform-profile*/name")):
            notes.append("Profile selection follows the system power manager and advertised choices.")
    packs = root / "class/power_supply"
    for path in sorted(packs.glob("BAT[0-9]*/charge_control_end_threshold")):
        if read(path.parent / "type") == "Battery":
            value = read(path)
            if value.isascii() and value.isdigit() and len(value) <= 3 and 0 < int(value) <= 100:
                notes.append(f"Driver charge limit {int(value)}% · cached value, monitoring only.")
            block.append("end")
            break
    notes.append("Use asusd for supported Aura effects and custom curves. Vane leaves these unchanged.")
    return {"family": ("ASUS " + family).strip(), "drivers": drivers, "notes": tuple(notes),
            "guide": GUIDE, "block": tuple(block)}
