"""Dell and Alienware kernel evidence."""

from .oem_common import bound, profile, sensors


def probe(root, read, vendor, model):
    if vendor.casefold() not in ("dell", "dell inc.", "dell computer corporation", "alienware"):
        return None
    drivers = bound(root, "dell-laptop", "dell_smm_hwmon", "alienware-wmi-wmax")
    notes = []
    if not drivers:
        notes.append("No reviewed Dell driver binding detected. Check your distribution's kernel support.")
    if "dell-laptop" in drivers:
        notes.append("Battery settings and keyboard brightness depend on individual class interfaces.")
    if sensors(root, read, "dell_smm"):
        notes.append("Dell SMM fan telemetry available. Firmware retains fan control.")
    special = ("alienware" in (vendor + " " + model).casefold() or "alienware-wmi-wmax" in drivers
               or (root / "module/alienware_wmi_wmax").exists()
               or profile(root, read, "alienware-wmi"))
    if special:
        notes.append("Profile changes disabled. Alienware Performance can activate G-Mode.")
    return dict(family="Dell · Alienware" if special else "Dell", drivers=drivers,
                notes=tuple(notes), block=("profile", "service_profile") if special else (),
                guide=("https://docs.kernel.org/hwmon/dell-smm-hwmon.html", "Dell fan monitoring"))
