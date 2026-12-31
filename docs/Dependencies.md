# Dependencies and provenance

Vane is a Python GTK application. It contains no bundled Python wheels, drivers, fonts, vendor firmware or proprietary utilities. The packages below are external system interfaces on Ubuntu. Use your distribution's signed repositories and supported updates. Package versions outside the minimum requirements depend on the target system. The [installation guide](Installation.md) covers package names and commands.

### Required interfaces

| Project | Ubuntu packages | Purpose | Principal terms |
| --- | --- | --- | --- |
| [Linux](https://www.kernel.org/) | `linux` | Read-only procfs and sysfs telemetry as available | GPL-2.0-only with syscall exception |
| [Python](https://www.python.org/) | `python3` | System interpreter 3.10 or newer and standard library | PSF and included notices |
| [PyGObject](https://pygobject.gnome.org/) | `python3-gi` | System GI bindings | LGPL-2.1-or-later |
| [GLib](https://gitlab.gnome.org/GNOME/glib) | `gir1.2-glib-2.0` | GLib and GIO introspection | LGPL-2.1-or-later |
| [GTK](https://www.gtk.org/) | `libgtk-4-1`, `gir1.2-gtk-4.0` | GTK 4.8 or newer, UI and GDK introspection | LGPL-2.1-or-later |
| [Graphene](https://ebassi.github.io/graphene/) | `gir1.2-graphene-1.0` | Widget geometry | MIT |
| [Pango](https://www.pango.org/) | `gir1.2-pango-1.0` | Text layout | LGPL-2.0-or-later and LGPL-2.1-or-later |
| [Pycairo](https://cairographics.org/pycairo/) | `python3-cairo` | Charts and keyboard rendering | LGPL-2.1 or MPL-1.1 |

### Optional integrations

| Project | Ubuntu packages | Purpose | Principal terms |
| --- | --- | --- | --- |
| [Polkit](https://github.com/polkit-org/polkit) | `pkexec`, `polkitd` | Administrator authentication and optional helper | LGPL-2.0-or-later and MIT |
| [systemd](https://systemd.io/) | `systemd` | Active login verification through logind | LGPL-2.1-or-later |
| [D-Bus](https://dbus.freedesktop.org/) | `dbus` | System service and profile access | GPL-2.0-or-later or AFL-2.1 |
| [Power Profiles Daemon](https://upower.pages.freedesktop.org/power-profiles-daemon/) | `power-profiles-daemon` | Existing power manager, when supported | GPL-3.0-only |
| [NVIDIA](https://docs.nvidia.com/deploy/nvidia-smi/) | `nvidia-smi` | GPU queries on active devices. Use the utility matched to your driver | NVIDIA proprietary terms |
| [PCI IDs](https://pci-ids.ucw.cz/) | `pci.ids` | PCI model names | GPL-2.0-or-later or BSD-3-Clause |
| [Bash](https://www.gnu.org/software/bash/) | `bash` | Editable fan prompt with a supported terminal | GPL-3.0-or-later |
| [Core utilities](https://www.gnu.org/software/coreutils/) | `coreutils` | Source launcher, manual setup and command preview workflow. Provider varies by distribution | Provider-specific |
| [sudo](https://www.sudo.ws/) | `sudo` | Manually executed fan command only | Provider-specific |

Linux and nvidia-smi in the inventory denote interfaces rather than literal packages to install. The kernel, interpreter and GI libraries already provide their indirect dependencies. Vane checks a specific Linuwu-Sense module revision for some Acer controls. The [reviewed upstream source](https://github.com/0x7375646F/Linuwu-Sense) remains an external dependency. A matching module srcversion does not prove origin or signature. Review the exact kernel, driver and Secure Boot requirements before making any system change.

### Development tools

Git, dpkg-deb, desktop-file-utils and GTK's Broadway server support release checks. The optional CycloneDX validator uses python3-jsonschema and python3-referencing (MIT). It reads three schema files pinned in [the validator](../tools/validate_sbom.py) from the [CycloneDX 1.6 specification](https://github.com/CycloneDX/specification/tree/1.6/schema) (Apache-2.0). The schemas and validator dependencies are external.

The release inventories describe actual packaged file hashes and relevant system interfaces. The SBOMs omit distribution-specific versions when no version is bundled, indirect dependencies, development tools and the user's installed package inventory. They do not certify vulnerability status. See the [third-party notices](Attribution.md).
