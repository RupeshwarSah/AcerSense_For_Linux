"""MSI WMI fan monitoring and driver diagnostics."""

from .oem_common import bound, sensors


def probe(root, read, vendor, model):
    if vendor.casefold() not in ("msi", "micro-star international co., ltd.",
                                 "micro-star international co., ltd"):
        return None
    drivers = bound(root, "msi-wmi-platform", "msi-ec")
    notes = ["No direct EC, fan or vendor RGB commands."]
    if sensors(root, read, "msi_wmi_platform"):
        notes.append("MSI WMI fan inputs detected. Channel count depends on firmware.")
    elif "msi-wmi-platform" in drivers:
        notes.append("MSI WMI is bound without visible fan inputs.")
    else:
        notes.append("No MSI WMI fan driver detected. Check your distribution's kernel support.")
    return dict(family="MSI", drivers=drivers, notes=tuple(notes), block=(),
                guide=("https://github.com/torvalds/linux/blob/v7.0/drivers/platform/x86/msi-wmi-platform.c",
                       "MSI WMI driver"))
