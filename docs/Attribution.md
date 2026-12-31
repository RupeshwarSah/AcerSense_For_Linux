# Vane licensing and third-party notices

Copyright © 2026 RupeshwarSah and Vane contributors.

Vane is free software. You may redistribute and modify it under the GNU General Public License as published by the Free Software Foundation, **version 3 only** (SPDX identifier GPL-3.0-only). Vane is provided without warranty, including implied warranties of merchantability or fitness for a particular purpose. See [LICENSE](../LICENSE) for the full terms. The Debian packages include the license in their copyright files. [Corresponding source for v5.0.0](https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/Vane-v5.0.0.zip) includes the packaging and installation scripts.

Vane is an independent project. Vendor and product names identify compatibility. No manufacturer endorsement is implied.

## What the archives contain

The project supplies the Python GTK application, standalone Python helper, authorization policy, desktop launcher, tests, documentation, packaging definitions and release tools. The Vane mark in vane/vane.svg uses a repeated vector blade. The dials and profile symbols in vane/art.py use project drawing routines. CSS, keyboard illustrations and charts render locally. Inspection of these materials found no copied PredatorSense GUI, firmware, vendor artwork, font files, kernel driver sources or vendored libraries.

GTK resolves symbolic icon names through the user's installed theme. Text uses installed fonts. Examples on the inspected Ubuntu desktop include [Adwaita](https://download.gnome.org/sources/adwaita-icon-theme/) 50.0-1, with per-file CC BY-SA and LGPL terms, and [Ubuntu fonts](https://design.ubuntu.com/font/) 0.869+git20240321-0ubuntu2 under Ubuntu Font Licence 1.0. Desktop captures can show theme assets. The screenshots illustrate the running application with system theme icons and fonts. No theme or font files are bundled.

## System interfaces and third-party notices

The companion [dependency inventory](Dependencies.md) is part of this report. Its tables identify the Ubuntu interfaces, purposes, optional components, principal licenses, provenance checks and vulnerability coverage. Local package notices are available under `/usr/share/doc/<package>/copyright`. License summaries are pointers to those notices.

| Source or project | Relationship and review |
| --- | --- |
| [Linux licensing rules](https://docs.kernel.org/process/license-rules.html) | Linux as a whole uses GPL-2.0-only with the syscall exception. Individual files may carry different terms. Vane uses userspace interfaces from Linux 7.0 including sysfs, procfs, hwmon, power supply, DRM, LEDs and platform profiles. No kernel headers or implementations are bundled. |
| [Linuwu-Sense](https://github.com/0x7375646F/Linuwu-Sense/tree/4483b6c38b9bb963ac9ada9ca476578e0c63cc08) | Optional external Acer driver. The repository LICENSE contains GPLv3. The [driver source](https://github.com/0x7375646F/Linuwu-Sense/blob/4483b6c38b9bb963ac9ada9ca476578e0c63cc08/src/linuwu_sense.c) declares GPL-2.0-or-later and credits Carlos Corbacho and earlier acer_acpi work by E.M. Smith and Carlos Corbacho. Preserve this distinction if ever considering driver redistribution. No driver binary or source is included here. |
| [ASUS Linux and asusctl](ASUS.md) | Reference release 6.5.0. The upstream [workspace manifest](https://github.com/OpenGamingCollective/asusctl/blob/main/Cargo.toml) declares MPL-2.0. Only presence checks and compatibility guidance. No daemon, client, library or assets bundled. |
| [Lenovo](Lenovo.md), [other brands](Brands.md) and [Framework](Providers.md) | Linux 7.0 vendor drivers supply documented interfaces. [LenovoLegionLinux](https://github.com/johnfanv2/LenovoLegionLinux) v0.2.0 and [MSI EC](https://github.com/MControlSuite/msi-ec) are GPL-2.0 reference projects. No downloaded components or project code. MSI EC was an unpinned contextual reference only. |
| GTK, GLib/GIO, PyGObject, Graphene, Pango, Cairo, Pycairo and CPython | External system libraries. Their LGPL, MIT, MPL and PSF notices and versions are listed in Dependencies.md. Preserve the applicable notices and review source and relinking obligations if bundling libraries in future. |
| D-Bus, systemd, polkit, power-profiles-daemon, terminals, command-line utilities, PCI IDs and NVIDIA | System-provided integrations. No repackaged utilities, PCI database or NVIDIA proprietary binaries. External versions, privileges and license notes appear in Dependencies.md. |
| Git, dpkg-deb, desktop-file-utils and verification tools | Used externally for development and packaging. No tool binaries included. Review source availability, notices and redistribution terms again if changing this boundary. |

Redistributors should preserve the applicable notices and provide the corresponding source under the GPL. Vendor names are trademarks of their respective owners. No affiliation or endorsement is implied.

## Offline software bill of materials

Run from the corresponding checkout as a regular user. Supply the full release commit and each local artifact separately to produce deterministic [CycloneDX 1.6 JSON](https://cyclonedx.org/docs/1.6/json/) sidecars. For example, using the release commit and source archive path as shell variables,

```sh
python3 -B tools/sbom.py --commit "$commit" "$artifact" > "$artifact.cdx.json"
```

Multiple paths from the same release produce a combined inventory. The tool uses only Python's standard library and, for Debian packages, the installed dpkg-deb. It reads packaged files and package control metadata without installing anything. Use reviewed Vane builds only. Each archive and regular member receives a SHA-256 digest. The supplied commit is a caller assertion. Digests allow comparison against known inputs and require an independent trusted reference for authentication.

The inventory lists relevant external interfaces rather than a snapshot of the build machine. The optional helper inventory narrows the dependency list. Release tools check file hashes and component references and validate the CycloneDX JSON structure. These checks do not establish completeness, trust or security.
