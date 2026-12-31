"""Vendor advice is descriptive and can veto capabilities, never grant them."""
from . import asus, lenovo, dell, hp, msi, framework

PROBES = (asus, lenovo, dell, hp, msi, framework)
GUIDE = ("https://docs.kernel.org/userspace-api/sysfs-platform_profile.html",
         "Linux platform profiles")
ACER = ("https://github.com/0x7375646F/Linuwu-Sense", "Linuwu-Sense documentation")


def annotate(report, root, read):
    if report.vendor == "Acer":
        report.extras["guide"] = ACER
        report.extras["family"] = "Acer"
        report.extras["advice"] = ("Reviewed driver detected. Recheck after kernel updates."
                                    if report.group else "A matching Acer driver is required for Acer controls.")
        return ()
    for backend in PROBES:
        item = backend.probe(root, read, report.vendor, report.model)
        if not item:
            continue
        report.extras.update(family=item["family"], guide=item["guide"],
                             advice="\n".join(item["notes"]))
        report.drivers = tuple(dict.fromkeys((*report.drivers, *item["drivers"])))
        if item["drivers"]:
            report.driver = ", ".join(item["drivers"])
            report.revision = "Kernel " + report.kernel
        return item.get("block", ())
    report.extras.update(family="Generic Linux", guide=GUIDE,
                         advice="Profiles and monitoring depend on interfaces exposed by your kernel.")
    return ()
