<p align="center"><img src="vane/vane.svg" width="88" height="88" alt="Vane fan icon"></p>

# Vane

A native Linux laptop hardware monitoring and control center.

**[Quick Installation](#quick-installation) · [Start Using Vane](#start-using-vane) · [Download Latest Release](https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/latest) · [Compatibility](#compatibility) · [Screenshots](#screenshots)**

![Linux](https://img.shields.io/badge/platform-Linux-263340) ![Python 3.10 or newer](https://img.shields.io/badge/Python-3.10%2B-3776AB) ![GTK 4](https://img.shields.io/badge/GTK-4.8%2B-128073) [![GPL version 3 only](https://img.shields.io/badge/license-GPL--3.0--only-6346a3)](LICENSE)

**[Download the v5.0.0 ZIP](https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/Vane-v5.0.0.zip)** · [Ubuntu desktop package](https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/vane_5.0.0-1_all.deb) · [Checksums](https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/SHA256SUMS)

![Vane Overview showing live CPU and GPU readings, the Balanced profile and two fan speed readings](docs/assets/screenshots/Overview.png)

## Quick Installation

**New to Linux? Start with the ZIP.** You can read sensors as a normal user without installing the hardware helper. Choose one installation method. The commands below target Ubuntu with a graphical desktop. See [System requirements](#system-requirements) for other distributions.

The downloads are **unsigned**. Check the repository name and verify the SHA-256 checksum before extracting or installing. A matching hash detects differences from the manifest. It cannot authenticate a compromised download site. **Stop if the check fails or the filename does not match.**

### Method 1 — Download and run the ZIP

1. Open a terminal. Install the desktop libraries and download tools. Review the changes proposed by apt.

```bash
sudo apt update
sudo apt install python3 python3-gi python3-cairo gir1.2-gtk-4.0 \
    gir1.2-glib-2.0 gir1.2-graphene-1.0 gir1.2-pango-1.0 wget unzip coreutils
```

2. Download the [ZIP](https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/Vane-v5.0.0.zip) and [SHA256SUMS](https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/SHA256SUMS) into a permanent folder. These commands stop if an earlier download or extraction is already present.

```bash
mkdir -p "$HOME/Applications/Vane" &&
cd "$HOME/Applications/Vane" &&
test ! -e Vane-v5.0.0 &&
test ! -e Vane-v5.0.0.zip &&
test ! -e SHA256SUMS &&
wget https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/Vane-v5.0.0.zip &&
wget https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/SHA256SUMS &&
grep '  Vane-v5\.0\.0\.zip$' SHA256SUMS | sha256sum --check --strict -
```

**Already downloaded in your browser?** Move the ZIP and checksum file into an empty `Applications/Vane` folder inside your home folder. Keep the names unchanged. Run just the check below instead of downloading again.

```bash
cd "$HOME/Applications/Vane" &&
grep '  Vane-v5\.0\.0\.zip$' SHA256SUMS | sha256sum --check --strict -
```

3. Look for `Vane-v5.0.0.zip: OK`. After verification, extract and launch Vane.

```bash
cd "$HOME/Applications/Vane" &&
unzip Vane-v5.0.0.zip &&
cd Vane-v5.0.0 &&
chmod +x run.sh &&
./run.sh
```

In a file manager you can instead right-click the verified ZIP, choose **Extract Here**, open the folder containing `run.sh`, then choose **Open in Terminal** and run `chmod +x run.sh && ./run.sh`.

4. **Optional launcher** — Close Vane, then register it in the application menu.

```bash
cd "$HOME/Applications/Vane/Vane-v5.0.0" &&
python3 install-launcher.py
```

Keep that folder in place. Next time, open **Vane** from the menu or run `"$HOME/Applications/Vane/Vane-v5.0.0/run.sh"`. Continue to [Start Using Vane](#start-using-vane).

### Method 2 — Install Debian packages

The [desktop package](https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/vane_5.0.0-1_all.deb) includes the application and launcher. The privileged helper is separate. Start with a fresh directory.

```bash
sudo apt update
sudo apt install wget coreutils
mkdir -p "$HOME/Applications/Vane" &&
mkdir "$HOME/Applications/Vane/debs-v5.0.0" &&
cd "$HOME/Applications/Vane/debs-v5.0.0" &&
wget https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/vane_5.0.0-1_all.deb &&
wget https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/SHA256SUMS &&
grep '  vane_5\.0\.0-1_all\.deb$' SHA256SUMS | sha256sum --check --strict - &&
apt-get -s install ./vane_5.0.0-1_all.deb
```

After an OK result and a successful simulation, review the proposed changes. Install in the same terminal, then launch with `vane`.

```bash
sudo apt install ./vane_5.0.0-1_all.deb
vane
```

<details>
<summary>Optional privileged helper for the Debian package</summary>

First close Vane. Check for an existing manual installation with these read-only commands.

```bash
ls -ld /usr/libexec/vane-helper /usr/share/polkit-1/actions/dev.vane.Vane.policy
dpkg-query -S /usr/libexec/vane-helper
dpkg-query -S /usr/share/polkit-1/actions/dev.vane.Vane.policy
```

On a fresh system, expect both files to be absent and neither path owned by a package. **If a file exists or a package owns either path, stop.** Follow the [ownership and migration guide](docs/Installation.md#check-both-paths-first). Never install over an unmanaged helper.

On a fresh system with the matching desktop installed, download the [helper package](https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/vane-helper_5.0.0-1_all.deb) and use the same manifest.

```bash
cd "$HOME/Applications/Vane/debs-v5.0.0" &&
test ! -e vane-helper_5.0.0-1_all.deb &&
wget https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/vane-helper_5.0.0-1_all.deb &&
grep '  vane-helper_5\.0\.0-1_all\.deb$' SHA256SUMS | sha256sum --check --strict - &&
apt-get -s install ./vane-helper_5.0.0-1_all.deb
```

Proceed only if verification and simulation succeeded and you trust the privileged code.

```bash
sudo apt install ./vane-helper_5.0.0-1_all.deb &&
/usr/share/vane/setup-helper.py verify
```

Open Vane again and check **Settings → Security**. Use apt to manage package-owned files.

</details>

### Method 3 — Clone from GitHub

For development, install Git and the desktop libraries. The commands select the first stable tag.

```bash
sudo apt update
sudo apt install git python3 python3-gi python3-cairo gir1.2-gtk-4.0 \
    gir1.2-glib-2.0 gir1.2-graphene-1.0 gir1.2-pango-1.0
git clone https://github.com/RupeshwarSah/AcerSense_For_Linux.git &&
cd AcerSense_For_Linux &&
git switch --detach v5.0.0 &&
./run.sh
```

A detached HEAD is expected for a release tag. For development, preserve any edits first, then use `git switch main` and `git pull --ff-only`. To upgrade a stable checkout, fetch with `git fetch origin --tags`, review the release and switch to its tag. Keep source and package installations separate.


## Start Using Vane

1. **Open Vane as your usual desktop user.** Use the application menu, `vane` for the package or `./run.sh` in a source folder. Monitoring works while locked. If a helper is already installed, cancel the prompt to stay locked. You can turn off **Request authentication on startup** in Settings.
2. **Read Overview.** Inspect CPU load, GPU activity, temperatures and fan RPM. Expand **Core temperatures** or **Sensor details** for a closer look. A dash means a value is unavailable. Sleeping GPUs can have gaps.
3. **Check Hardware and Diagnostics.** Look for detected drivers, available controls and conflicting services. An RPM sensor alone cannot establish that a fan is controllable.
4. **Enable controls only if needed.** Follow the [helper guide](docs/Installation.md#optional-hardware-controls) for your chosen method. For a ZIP or clone, [check both system paths](docs/Installation.md#check-both-paths-first) before [manual setup](docs/Installation.md#manual-helper-for-zip-or-git). Reopen Vane, check **Settings → Security**, choose **Unlock** and authenticate in your desktop's PolicyKit prompt.
5. **Choose a system profile** on Overview. This changes the laptop's power and thermal policy immediately. Quiet, Balanced and Performance depend on the platform. The reviewed Acer driver requires AC for Quiet and Performance. Quiet may restore automatic cooling. Vane excludes Turbo.
6. **Choose a fan mode** on Cooling. This sets who controls fan speed. Select **Automatic** if unsure. **Custom** lets you adjust each supported channel independently. **High** requests 100% on both supported Acer channels. Review the targets, then select **Apply**. A target is a percentage, while RPM is the measured speed. **Zero means firmware control only on a backend with that verified convention.** Never assume this for another driver. Watch the temperatures and RPM after a change.
7. **Adjust lighting or charging** only where offered. Use **Keyboard → Apply lighting** for a four-zone effect and visually confirm it, or adjust supported brightness. On Acer, the **Battery → Limit charging to 80%** switch sends its request immediately. Other drivers may expose a charge mode or thresholds with an Apply button.
8. **Compare readings and save a preset.** History shows 1, 5 or 15 minutes of the current session. In Presets, name a group, select changes, save, then review before applying. Presets never run automatically. Earlier changes can persist if a later step fails.
9. **Finish safely.** On supported hardware choose **Cooling → Automatic → Apply** and confirm the result before **Lock controls**. Locking, quitting or uninstalling can leave previous settings in effect.

**Restore automatic fans on normal exit** is off by default. It only attempts restoration of unchanged targets applied by Vane during the current unlocked session on the same power source. A lock, crash, suspend, power change or external command can prevent restoration. Manual terminal commands use separate authorization and bypass the session safeguards. See [Using Vane](docs/Using-Vane.md) for detailed procedures and [screenshots](#screenshots) for the controls.

## About Vane

Vane began as a Linux alternative to PredatorSense. Checking a laptop's temperatures and changing a supported fan target often meant switching between several tools and a terminal. Vane brings those tasks into a native GTK 4 interface. It now recognizes interfaces across multiple laptop brands.

Vane checks what Linux actually exposes. A detected brand can help identify a driver or rule out a risky operation. It cannot grant access by itself. Monitoring works independently of the optional privileged helper.

Vane is an independent community project with no official affiliation with Acer or any other manufacturer.

## Features

| Available without unlocking | Optional changes on supported hardware |
| --- | --- |
| CPU and GPU activity, temperatures, fan RPM, RAM and root filesystem usage | Quiet, Balanced and Performance system profiles |
| Battery capacity, health and available power readings | Charging protection, thresholds and supported charge modes |
| Session history, sensor details, hardware and driver detection | Automatic, Custom and High cooling with confirmation for low fixed targets |
| Local diagnostics, preferences, System, Light and Dark themes | Keyboard backlight brightness or supported four-zone RGB |
| Create and review local presets and command previews | Apply selected preset steps in an authenticated session |

All readings depend on available sensors. See [sensor sources](docs/Sensors.md), [charge limits](docs/Limits.md) and the [change history](CHANGELOG.md).

## Screenshots

Select an image to inspect the full view. These are Vane windows. Battery, Diagnostics and Settings use simulated data for privacy. The other views show the development laptop. Visible controls do not establish physical write testing.

| Overview · load, profiles and temperatures | Cooling · measured speeds and targets | History · session trends |
| --- | --- | --- |
| ![Overview](docs/assets/screenshots/Overview.png) | ![Cooling](docs/assets/screenshots/Cooling.png) | ![History](docs/assets/screenshots/History.png) |
| **Presets** · review changes | **Keyboard** · lighting preview | **Battery** · simulated readings |
| ![Presets](docs/assets/screenshots/Presets.png) | ![Keyboard](docs/assets/screenshots/Keyboard.png) | ![Battery with simulated data](docs/assets/screenshots/Battery.png) |
| **Hardware** · detected capabilities | **Diagnostics** · simulated report | **Settings** · simulated environment |
| ![Hardware](docs/assets/screenshots/Hardware.png) | ![Diagnostics with simulated data](docs/assets/screenshots/Diagnostics.png) | ![Settings with simulated data](docs/assets/screenshots/Settings.png) |

## Compatibility

**Physical verification covers read-only discovery and monitoring on the Acer Predator Helios Neo 16 PHN16-71.** No live hardware writes were tested for this release. Fixture tests use simulated interfaces. Upstream documentation describes Linux or driver behavior. Neither validates a particular laptop in person. Experimental entries have limited evidence, unsupported entries exclude specific controls, and unknown models have no confirmed vendor path.

| Laptop | Evidence | What to expect |
| --- | --- | --- |
| Acer Predator | PHN16-71 physically verified for reads only. Selected models fixture tested. PH315-52/53 experimental. | Eligible Linuwu-Sense profiles, fans, charge limiter and backlight timeout. Four-zone RGB confined to PHN16-71 and PHIN16-71. |
| Acer Nitro | Selected models fixture tested. Some explicitly unsupported. | Driver-dependent controls on listed models. No Predator RGB. |
| Acer Aspire | Unknown for vendor controls | Standard Linux sensors where available. |
| Acer Swift | Unknown for vendor controls | Standard Linux sensors where available. |
| [ASUS](docs/ASUS.md) | Fixture tested, upstream documented | Driver detection and eligible generic controls. No custom fan curves. |
| [Lenovo](docs/Lenovo.md) | Fixture tested, upstream documented | Selected ThinkPad thresholds or IdeaPad conservation. No experimental fan control. |
| [Dell](docs/Brands.md) | Fixture tested, upstream documented | Selected charging controls. No SMM commands or Alienware profile writes. |
| [HP](docs/Brands.md) | Fixture tested, upstream documented | Sensors and eligible generic controls. HP WMI profile writes blocked. |
| [MSI](docs/Brands.md) | Fixture tested, upstream documented | Detection and standard interfaces. No embedded controller or RGB commands. |
| [Framework](docs/Providers.md) | Fixture tested, upstream documented | Available Linux hardware monitors. Firmware manages cooling. |
| Generic Linux laptops | Fixture tested at interface level | Available sensors and validated profile or brightness providers. No generic PWM writes. |

Check [the model database](docs/compatibility.json) and **Hardware** on your own system. Firmware, Linux kernel, exact model, installed drivers, exposed interfaces, power state and other controllers all affect availability.

## System requirements

- **Desktop** — Linux with procfs and sysfs, system Python 3.10+, GTK 4.8+, PyGObject, Pycairo, GLib, Pango and Graphene introspection data.
- **Optional helper** — A kernel with pidfd support, system Python GI bindings at Debian-style paths, an active local graphical systemd-logind session, system D-Bus, pkexec, polkitd and a desktop PolicyKit agent.
- **Optional sensors and controls** — Model-specific kernel drivers, a compatible power profile provider and NVIDIA's matching `nvidia-smi` utility where applicable. Basic monitoring needs no vendor utility.

The development desktop was **Ubuntu 26.04.1 with GNOME**. Package checks cover apt simulation and isolated non-root dpkg installation, reinstallation and removal with simulated dependency records and triggers disabled. Full host installation, live authorization and physical writes remain untested for this release. Other distributions and Ubuntu releases are unverified. Check the [dependency inventory](docs/Dependencies.md) and [distribution notes](docs/Installation.md#requirements).

## Linuwu-Sense and Acer hardware support

[Linuwu-Sense](https://github.com/0x7375646F/Linuwu-Sense) is a third-party kernel driver that exposes additional Acer firmware controls. Vane checks specific model, module revision, binding and interface combinations for Acer fan targets, performance profiles, battery limiting, backlight timeout and supported RGB. Linux can still supply CPU, memory, storage, temperatures, battery data and some RPM or GPU readings independently.

These checks only read Linux's view of the driver.

```bash
test -d /sys/module/linuwu_sense && echo "Linuwu-Sense is loaded"
cat /sys/module/linuwu_sense/srcversion
readlink -f /sys/devices/platform/acer-wmi/driver/module
```

A missing path is possible. Compare **Hardware** with the [upstream model list and guidance](https://github.com/0x7375646F/Linuwu-Sense) and Vane's [compatibility database](docs/compatibility.json). A matching revision alone cannot establish trust.

Kernel modules have system-wide privileges and can destabilize the machine or expose unsafe controls. Under Secure Boot your distribution may require a signed module and enrollment of a trusted Machine Owner Key (MOK). Keep Secure Boot enabled. On Ubuntu, consult the [module signing guidance](https://wiki.ubuntu.com/UEFI/SecureBoot) and verify the key owner before enrollment. Vane never bundles, installs, builds or loads this driver.

## Security and privacy

```mermaid
flowchart TD
  A[Vane GTK application] -->|PolicyKit authorization| B[Restricted privileged helper]
  B --> C[Linux kernel interfaces]
  A -->|Read sensors| C
  C --> D[Hardware drivers]
  D --> E[Firmware and hardware]
```

The GUI runs as your desktop user. Each new helper session needs administrator authentication. Vane stores no administrator password. The helper accepts a limited set of typed operations, checks capabilities and conflicts, and rejects arbitrary commands or paths. Some profile operations use an existing system service. The helper exits on lock or loss of its parent. It is separate from the optional terminal workflow.

Preferences and presets stay in your user profile. Diagnostic exports are created locally. Vane sends no automatic telemetry. Inspect each report or screenshot before sharing it. Read the [security model](SECURITY.md) and [architecture](docs/Architecture.md) before enabling hardware changes.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| No window, missing Python module or GTK error | Start from a terminal inside your graphical session. Recheck the desktop packages in [Quick Installation](#quick-installation). Use the system Python and system GI bindings. |
| Permission denied on `run.sh` | In the trusted extracted folder run `chmod +x run.sh`. Check that your filesystem permits execution. |
| Missing fans, charge limits or lighting | Check **Hardware** for separate sensor and control support. Confirm the driver, model, power source and available interfaces. A helper cannot add a missing driver. |
| GPU temperature missing or GPU suspended | Some devices expose readings only while active. Recheck while using the GPU normally. For NVIDIA, check the utility supplied with your installed driver. |
| Unsupported laptop | Continue monitoring. Read [Compatibility](#compatibility) and report the model family and missing capability without identifiers. |
| Helper missing or incompatible | Check [both privileged paths](docs/Installation.md#check-both-paths-first). Verify the installed release. Use its original installation method to update a known pair. Stop on mixed ownership or unknown files. |
| Authentication failed | Continue locked. Check for an active local graphical login, a working PolicyKit agent and matching helper. Never elevate the GUI. |
| Launcher missing or opens the wrong copy | Check the source directory and [user launcher](docs/Installation.md#launcher-management). Restart the desktop session if the menu has not refreshed. |
| Another controller is active | Check **Diagnostics** and use one controller per setting. Avoid simultaneous fan, RGB or power managers. |
| Driver blocked by Secure Boot | Check the distribution's module signature and trust requirements with the driver maintainer. Keep Secure Boot enabled. |

## Updating and uninstalling

First restore any cooling, charging, lighting or profile settings you want to keep, lock and close Vane. Removal cannot undo firmware settings. Keep your old trusted source folder until you have checked any manual helper.

| Method | Update | Remove |
| --- | --- | --- |
| ZIP | Verify a new release in a fresh folder and recreate your launcher. | Remove any manual helper and user launcher first. Move only the old extracted folder to Trash. |
| Git | Save edits, fetch tags and select a reviewed version. Use `git pull --ff-only` on a clean main branch. | Remove the manual helper and user launcher first. Save your work before moving the checkout to Trash. |
| Debian packages | Verify downloads and upgrade the desktop and any installed helper together using apt. | Use `sudo apt remove vane-helper` if installed, then `sudo apt remove vane`. Review the proposed changes. |
| Manual helper | Verify ownership and the old pair, then follow the [update procedure](docs/Installation.md#updating-and-uninstalling). | Only for a verified manual pair, use `./setup-helper.py verify && ./setup-helper.py remove` in its trusted source folder. Recheck both paths. |

[Inspect and remove your user launcher](docs/Installation.md#launcher-management) only if it belongs to this installation. Preferences and presets survive upgrades. Back up `$HOME/.config/vane/preferences.json` or the equivalent under an absolute `XDG_CONFIG_HOME`. To reset them, close Vane and follow the [single-file removal instructions](docs/Installation.md#updating-and-uninstalling).

## Project architecture

The desktop gathers readings, identifies providers and presents available actions. Driver-specific checks can restrict access. The installed helper independently validates requests. The [architecture guide](docs/Architecture.md) describes the boundaries, [provider guide](docs/Providers.md) covers conflicts and [performance notes](docs/Performance.md) explain measurement limits.

### Project structure

| Path | Contents |
| --- | --- |
| `vane/` and `vane/backends/` | GTK application, charts, platform discovery and supported providers |
| `helper/` and `setup-helper.py` | Privileged program, PolicyKit action and manual deployment checks |
| `run.sh` and `install-launcher.py` | Source startup and user desktop registration |
| `docs/` | Guides, driver evidence, model database and screenshots |
| `tests/` | Unit, fixture and GTK integration tests |
| `packaging/` and `tools/` | Package definitions, validation, source ZIP and SBOM tools |

### Building from source

Python runs directly from a [checkout](#method-3--clone-from-github). For Debian packages, install the [build requirements](docs/Installation.md#building-debian-packages) and run `/usr/bin/python3 -IB packaging/build.py .local/debs`. To reproduce the source ZIP from a reviewed release checkout with Git, run `python3 -IB tools/release.py .local/Vane-v5.0.0.zip`. Use a new output path. See [SBOM generation](docs/Attribution.md#offline-software-bill-of-materials).

### Running automated tests

Install the desktop dependencies first. From a source directory, run these as a regular user.

```bash
/usr/bin/python3 -B -m unittest discover -s tests
/usr/bin/python3 -IB tools/check.py
```

The default suite skips opt-in GTK checks. With GTK's `gtk4-broadwayd` available, run `/usr/bin/python3 -IB tools/test_gtk.py` for the full suite on a temporary display. Tests use fixtures and mocks for changes to hardware. Do not use real writes to reproduce a test.

## Known limitations

- No universal fan control, Turbo, raw embedded-controller access or guaranteed temperature outcome.
- Some firmware writes lack readback. Conflicts can go undetected, especially with custom scripts.
- History is session-only. Preset steps can partially succeed. Automatic restoration is conditional.
- Distribution packages and release checksums are unsigned. Review the [security considerations](SECURITY.md).

## Development roadmap

Priorities are wider read-only model evidence, more distribution testing and a signed release workflow. New hardware controls need documented interfaces and independent safety checks. These priorities are proposals without scheduled delivery dates.

## Contributing

Start with the [architecture](docs/Architecture.md) and [changelog](CHANGELOG.md). Keep changes focused. Add synthetic fixtures for success, missing interfaces and unsafe inputs. Explain how you tested the change. Please keep personal information, machine logs and real device exports out of patches.

### Reporting bugs

[Open an issue](https://github.com/RupeshwarSah/AcerSense_For_Linux/issues) with your Vane version, installation method, distribution, kernel version, model family, expected result and reproduction steps. Inspect any attachments for personal details first.

### Security reporting

Follow [private reporting guidance](SECURITY.md#reporting-a-vulnerability). Keep sensitive details and exploit instructions out of public issues.

## Acknowledgements and third-party dependencies

Thanks to the Linux kernel, GNOME, Python, Linuwu-Sense and laptop driver communities. See [third-party notices](docs/Attribution.md) and the [dependency inventory](docs/Dependencies.md) for sources and licensing. Linux drivers and vendor utilities remain separate.

## License

Vane is distributed under the [GNU General Public License version 3 only](LICENSE) (GPL-3.0-only), without warranty. The [source ZIP](https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/Vane-v5.0.0.zip) includes the corresponding source and build scripts.
