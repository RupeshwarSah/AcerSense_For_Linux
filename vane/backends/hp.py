"""HP WMI support varies by firmware and board."""

from .oem_common import bound, profile, sensors


def probe(root, read, vendor, model):
    if vendor.casefold() not in ("hp", "hewlett-packard", "hp inc."):
        return None
    drivers = bound(root, "hp-wmi")
    notes = []
    if not drivers:
        notes.append("HP WMI binding unavailable. Standard Linux monitoring remains available.")
    if sensors(root, read, "hp_wmi"):
        notes.append("HP WMI fan readings available. Cooling remains under firmware control.")
    special = ("omen" in model.casefold() or "hp-wmi" in drivers or (root / "module/hp_wmi").exists()
               or profile(root, read, "hp-wmi"))
    if special:
        notes.append("Profile changes disabled. Some HP boards can activate Turbo through Performance.")
    return dict(family="HP", drivers=drivers, notes=tuple(notes),
                block=("profile", "service_profile") if special else (),
                guide=("https://github.com/torvalds/linux/blob/v7.0/drivers/platform/x86/hp/hp-wmi.c",
                       "HP WMI driver"))
