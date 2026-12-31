# Installing, updating and removing Vane

**Start with monitoring.** Download the [v5.0.0 release](https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/tag/v5.0.0) and choose one desktop method below. Launch Vane as your ordinary desktop user. You can cancel any authentication prompt and continue reading sensors. To avoid a prompt on later launches, turn off **Settings → Security → Request authentication on startup**.

| Method | Good for | Start again |
| --- | --- | --- |
| [ZIP](#zip) | Running from a folder you own | `"$HOME/Applications/Vane/Vane-v5.0.0/run.sh"` |
| [Debian packages](#debian-packages) | A system launcher and package-managed removal | `/usr/bin/vane` |
| [Git](#git) | Reviewing or modifying the source | `./run.sh` from the checkout |

All three offer the same [features](Using-Vane.md). Most devices will have some unavailable controls. Read the [hardware notes](Providers.md) before installing anything extra. See [optional hardware controls](#optional-hardware-controls) for privileged changes.

## Requirements

Use a Linux graphical desktop with system Python 3.10+, GTK 4.8+, PyGObject, Pycairo and GTK, GLib, Pango and Graphene introspection data. Vane uses Linux kernel interfaces, including procfs and sysfs. A specific laptop driver or GPU utility is optional for the desktop. See [dependencies](Dependencies.md) and [sensor details](Sensors.md).

The development and test platform was Ubuntu 26.04.1 with GNOME. Package construction and isolated checks do not establish that a full system installation, authentication or hardware writes work on your machine. Other distributions remain unverified. On Debian and Linux Mint, check available versions before using the apt commands. On Fedora, openSUSE or Arch, look up these libraries with your distribution's package manager and try the source desktop. The optional helper requires Debian-style system Python bindings under `/usr/lib/python3/dist-packages`. Never add user packages to the privileged interpreter.

For ZIP or Git on Ubuntu, install the desktop dependencies first. The download commands also use wget, unzip and sha256sum. Read the proposed package changes before accepting.

```sh
sudo apt update
sudo apt install python3 python3-gi python3-cairo gir1.2-gtk-4.0 \
    gir1.2-glib-2.0 gir1.2-graphene-1.0 gir1.2-pango-1.0 wget unzip coreutils
```

## ZIP

Use a fresh folder for each release. If the destination or downloads already exist, stop and inspect them first. These commands use the custom release asset. GitHub's automatically generated source archives have different filenames and checksums.

```sh
mkdir -p "$HOME/Applications/Vane" &&
cd "$HOME/Applications/Vane" &&
test ! -e Vane-v5.0.0 &&
test ! -e Vane-v5.0.0.zip &&
test ! -e SHA256SUMS &&
wget https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/Vane-v5.0.0.zip &&
wget https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/SHA256SUMS &&
grep '  Vane-v5\.0\.0\.zip$' SHA256SUMS | sha256sum --check --strict - &&
unzip Vane-v5.0.0.zip &&
cd Vane-v5.0.0 &&
chmod +x run.sh &&
./run.sh
```

**Stop if verification fails.** Expect `Vane-v5.0.0.zip: OK`. A checksum confirms a file matches the supplied list. An attacker who can change both can evade this check. Use the official release page, verify the account and repository, and compare against an independently trusted digest when available. The ZIP and Debian packages are unsigned.

If you downloaded the ZIP in a browser, also download [SHA256SUMS](https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/SHA256SUMS). Move both files into an empty `Applications/Vane` folder under your home folder. Keep the exact filenames. Run the following check.

```sh
cd "$HOME/Applications/Vane" &&
grep '  Vane-v5\.0\.0\.zip$' SHA256SUMS | sha256sum --check --strict -
```

After an OK result, right-click the ZIP in your file manager, choose **Extract Here**, then open the resulting `Vane-v5.0.0` folder. Open a terminal there and run `chmod +x run.sh && ./run.sh`. If your file manager created an additional directory, use the folder containing `run.sh`.

## Debian packages

These commands use Ubuntu's package manager. The desktop package includes the launcher, icon and reference files used to verify a helper. **It does not install an active helper or PolicyKit action.** Use a new, empty download directory and check the file before installation.

```sh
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

Proceed only if the checksum passed and the simulated changes are expected. Review apt's proposal again before accepting. Then open Vane from the applications menu or terminal.

```sh
sudo apt install ./vane_5.0.0-1_all.deb
/usr/bin/vane
```

A per-user launcher from a ZIP or Git checkout may take precedence in the menu. See [launcher management](#launcher-management).

## Git

Install the [desktop dependencies](#requirements), then clone the repository. These commands use the stable tag. The checkout will be in a detached HEAD state, appropriate for running that release.

```sh
sudo apt install git
mkdir -p "$HOME/Applications" &&
cd "$HOME/Applications" &&
git clone https://github.com/RupeshwarSah/AcerSense_For_Linux.git &&
cd AcerSense_For_Linux &&
git switch --detach v5.0.0 &&
./run.sh
```

For development, review `git status` and save your own changes on a branch. On a clean checkout, `git switch main` selects the development branch. You can use `git pull --ff-only` there to stop on divergent histories. To select a future stable release, fetch tags with `git fetch origin --tags`, review the release and switch to its exact tag with `git switch --detach` followed by the tag name.

## Launcher management

The Debian package registers its own launcher. For ZIP or Git, close Vane and run these commands inside the folder containing `run.sh`.

```sh
chmod +x run.sh
python3 install-launcher.py
```

Keep the folder in place. The launcher contains the full path to this copy. If you moved it, or a different launcher already exists, inspect the old entry first.

```sh
launcher="${XDG_DATA_HOME:-$HOME/.local/share}/applications/dev.vane.Vane.desktop"
cat -- "$launcher"
```

If this is your old Vane entry, remove only that entry with `rm -i -- "$launcher"` in the same terminal. Re-register from the desired source folder or open the packaged app. Leave the package-owned launcher in `/usr/share/applications` to apt.

## Optional hardware controls

Use the helper only if you want to change supported settings. The privileged executable can affect cooling, lighting, charging and performance. It requires system Python GI bindings, a Linux kernel with pidfd support, system D-Bus, a local active graphical systemd-logind session, pkexec, polkitd and a working desktop PolicyKit agent. Each new session requires administrator authentication. Never launch the GUI or the setup utility as root. See the [security model](../SECURITY.md) in the source archive or `/usr/share/doc/vane/SECURITY.md` in the desktop package.

### Check both paths first

Close every Vane window. On Debian-family systems run these read-only checks before installing, replacing or removing either privileged file.

```sh
ls -ld /usr/libexec/vane-helper /usr/share/polkit-1/actions/dev.vane.Vane.policy
dpkg-query -S /usr/libexec/vane-helper
dpkg-query -S /usr/share/polkit-1/actions/dev.vane.Vane.policy
```

| Finding | Next step |
| --- | --- |
| Both files absent and neither path owned | Expected on a fresh system. Choose the helper method matching your desktop below. |
| Both paths owned by `vane-helper` | Use apt for all changes. Check the installed version and integrity before unlocking. |
| Files exist without a package owner | Stop. Confirm how they were installed. Do not install a package over an unmanaged helper. |
| Partial installation, another package owner, link, unexpected permissions or unknown origin | Keep controls locked. Ask the system administrator to investigate before changing anything. |

A known manual installation can be checked with `./setup-helper.py verify` from its original trusted source directory. To migrate to packages, verify that pair, then use that same source's `./setup-helper.py remove` as the normal desktop user. This is an administrator-approved change. Recheck both paths before installing the packages. Keep the original trusted source until migration is complete. If you cannot verify the files or their origin, leave them alone.

### Package-managed helper

With the matching desktop package installed and both privileged paths clear, use the same verified release directory and checksum list as above.

```sh
cd "$HOME/Applications/Vane/debs-v5.0.0" &&
test ! -e vane-helper_5.0.0-1_all.deb &&
wget https://github.com/RupeshwarSah/AcerSense_For_Linux/releases/download/v5.0.0/vane-helper_5.0.0-1_all.deb &&
grep '  vane-helper_5\.0\.0-1_all\.deb$' SHA256SUMS | sha256sum --check --strict - &&
apt-get -s install ./vane-helper_5.0.0-1_all.deb
```

Only after checking the OK result and the simulated changes, run the following.

```sh
sudo apt install ./vane-helper_5.0.0-1_all.deb
/usr/share/vane/setup-helper.py verify
```

The helper package includes the executable, policy and copyright notice. For package-owned files use the setup utility only for verification.

### Manual helper for ZIP or Git

After the path checks, use a trusted release with the desktop dependencies installed. On an Ubuntu desktop already running systemd-logind and D-Bus, the authorization packages are `pkexec` and `polkitd`. Install missing dependencies only after reviewing apt's plan. From your verified source folder, run the setup tool as your normal user.

```sh
chmod +x setup-helper.py
./setup-helper.py install &&
./setup-helper.py verify
```

PolicyKit may prompt separately for each file. Verification checks the installed files against the current release and requires `root:root`, mode `0755` for the helper and `0644` for the policy. Cancellation may leave setup incomplete. Repeat the path checks and verification. Only resume a known installation. Never use `update` to work around an unexplained mismatch.

### Unlock and lock

Reopen Vane and review **Hardware** and **Settings → Security**. Select **Unlock** and approve the desktop prompt only if you initiated it. If the agent is unavailable, continue monitoring while you check your desktop session. Avoid relaxing security policies or sandbox restrictions. Select **Lock controls** when finished. Locking does not undo previous changes.

## Updating and uninstalling

Close Vane before changes. If you applied manual cooling, first return to **Automatic** where supported and verify the result. Restore any other desired settings before removing access. Settings can persist after a lock, exit, failure or removal. Back up your preferences and saved presets if needed.

| Installation | Update | Remove |
| --- | --- | --- |
| ZIP | Verify a newer archive and its own checksum list in a fresh folder. Recreate the launcher for the new folder. | Remove any manual helper and user launcher first. Move the extracted folder to Trash after checking its contents. |
| Git | Fetch and review a new tag as described [above](#git). Verify the old manual helper before switching versions. | Preserve your work and remove any manual helper and launcher first. Move only the checkout to Trash. |
| Manual helper | Check ownership and verify the previous pair from its trusted source. Review the new source, then run `./setup-helper.py update` and `./setup-helper.py verify` there. | Confirm both paths are manually owned. From the matching trusted source, run `./setup-helper.py verify && ./setup-helper.py remove`. Repeat the path checks. |
| Debian packages | Verify the new downloads. Pass the new desktop and any installed helper package together to apt in one command. Review the proposed changes and verify the helper again. | Use `sudo apt remove vane-helper` if installed, then `sudo apt remove vane`. Review apt's plan first. |

For an interrupted package operation inspect `dpkg --audit` and package ownership. Keep controls locked until a matching pair verifies. To switch to manual management, remove the package-managed helper first and check both paths again.

User preferences survive upgrades and removal. Vane uses an absolute `XDG_CONFIG_HOME` or defaults to `$HOME/.config`. To delete settings and saved presets deliberately, close Vane and inspect the exact file first. The following assumes the default location or a valid absolute override.

```sh
prefs="${XDG_CONFIG_HOME:-$HOME/.config}/vane/preferences.json"
ls -l -- "$prefs"
rm -i -- "$prefs"
```

## Building Debian packages

Start with a clean copy of the tagged source and review the inputs. Use a regular account with Python 3.10+ and dpkg 1.21.9 or newer. The output directory is local to the checkout. Rebuilding can replace existing packages with the same names.

```sh
/usr/bin/python3 -IB packaging/build.py .local/debs
cd .local/debs
sha256sum ./*.deb
dpkg-deb --info vane_5.0.0-1_all.deb
dpkg-deb --contents vane_5.0.0-1_all.deb
dpkg-deb --info vane-helper_5.0.0-1_all.deb
dpkg-deb --contents vane-helper_5.0.0-1_all.deb
```

Compare hashes between clean builds using the same toolchain. The packages have no maintainer scripts. Building does not install anything. See [third-party notices](Attribution.md) in the source tree or `/usr/share/doc/vane/copyright` on the packaged desktop for dependencies and licensing.
