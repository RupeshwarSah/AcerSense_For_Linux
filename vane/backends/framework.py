"""Framework monitoring through published kernel interfaces only."""
GUIDE = "https://knowledgebase.frame.work/framework-component-linux-support-matrix-B1gwmFtPgg"


def probe(root, read, vendor, model):
    if vendor != "Framework":
        return None
    drivers = []
    notes = ["Use firmware fan control. Raw EC access and fan targets are disabled."]
    for chip in (root / "class/hwmon").glob("hwmon*"):
        if read(chip / "name") not in ("cros_ec", "cros_ec_hwmon"):
            continue
        try:
            driver = (chip / "device/driver").resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if driver.parent == root / "bus/platform/drivers" and driver.name in (
                "cros-ec-hwmon", "cros_ec_hwmon"):
            drivers.append(driver.name)
    if not drivers:
        notes.append("No bound ChromeOS EC sensor driver. Showing generic readings.")
    return dict(family="Framework", drivers=tuple(drivers), notes=tuple(notes),
                guide=(GUIDE, "Framework Linux support matrix"), block=())
