# Hardware selection

The worker polls the static registry and independent hardware readers. A Report records each capability. Settings shows driver and access state. The compatibility matrix cannot enable controls. Unknown machines retain monitoring.

Acer requires exact DMI, bound module, live state, default parameters, revision and interface group. The new helper repeats these checks. A different srcversion fails closed. It identifies a module build without proving source provenance. Recheck driver compatibility after kernel changes.

Linuwu-Sense V4 uses CPU then GPU percentages. Zero requests automatic on that channel and 100,100 requests maximum cooling. Readback is a cached target. Only hwmon RPM measures speed. Quiet may reset targets to automatic. A single Acer provider is required. Quiet and Performance require AC. Performance selects balanced-performance because performance selects Turbo. The battery limiter is a boolean 80% policy. RGB is limited to PHN16-71 and PHIN16-71. Mainline Acer WMI is monitor-only.

V1 compatibility applies only to the original PHN16-71 configuration and pinned installed files. It relies on desktop preflight plus V1's original privileged validation. It does not backport the newer privileged checks. Never install V1 as a compatibility layer.

See [Linuwu-Sense](https://github.com/0x7375646F/Linuwu-Sense/blob/4483b6c38b9bb963ac9ada9ca476578e0c63cc08/src/linuwu_sense.c), [Linux acer-wmi](https://github.com/torvalds/linux/blob/master/drivers/platform/x86/acer-wmi.c) and [platform profiles](https://docs.kernel.org/userspace-api/sysfs-platform_profile.html).

## Generic providers

Monitoring runs independently of installation. See Sensors.md and Limits.md for signal and control contracts. The desktop and standalone helper independently resolve the active [power profiles service](https://upower.pages.freedesktop.org/power-profiles-daemon/gdbus-org.freedesktop.UPower.PowerProfiles.html), pin the bus owner, require a system account, reject inconsistent providers and respect profile holds. Absent a provider, one direct ACPI interface can supply profiles. On reviewed Acer hardware the service lacks a safe one-to-one mapping, so Vane uses only the Acer interface. OS power policy may change it later. Vane never reapplies a setting in response.

Generic controls require current helper bytes. Manual PWM, voltage, clocks, charge current, thermal policy and unknown interfaces are excluded. A manager conflict disables changes. The program never disables other tools.
