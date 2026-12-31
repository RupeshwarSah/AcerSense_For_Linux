# Security and hardware safety

## Reporting a vulnerability

On the repository's **Security** tab, use **Report a vulnerability** if available. If private reporting is unavailable, open an issue asking for a private channel. Omit exploit details, identifiers, private logs and credentials from public requests. Include the Vane version and a minimal reproduction with synthetic inputs where possible. Start with the latest published version. Earlier commits are historical snapshots.

## Before enabling controls

The GUI and setup utility must run as a normal desktop user. [Installation and removal](docs/Installation.md) explains how to inspect existing files and keep package-managed and manual installations separate. Release packages are unsigned. Checksums detect differences relative to a trusted manifest. They cannot establish the publisher's identity when downloaded from the same compromised location. Review the source and [external dependencies](docs/Dependencies.md) before elevating anything.

The helper runs isolated system Python, using system bindings and no user repository imports. Only the installed helper and standard system setup tools run with elevated privileges. Requests are limited to 512 bytes. The helper rejects arbitrary commands, file paths, backend names and arbitrary D-Bus methods. Vane does not collect or store passwords.

## Current release

The desktop runs as a normal user. The desktop package does not install an active helper. The optional V5 helper is separately reviewed. See docs/Installation.md before any deployment. The button for manual setup is restricted to a trusted source checkout. Never replace a package-owned helper with that tool. Vane checks both privileged paths, their parents, root ownership, regular file type, mode, link count and contents. Only an administrator can install or update a helper. The policy remains restricted to /usr/libexec/vane-helper with auth_admin for each local active session.

V5 adds a monotonically increasing request identifier echoed by each reply. A bounded pipe protocol limits request bursts to ten and replenishes two credits per second. Partial frames expire. Unrecognized keys, oversized messages, malformed replies and stale replies fail closed. The privileged process closes unrelated descriptors, checks pipe identity and ownership, uses the system Python in isolated mode, resets its environment and working directory, pins its parent with a pidfd and verifies the active graphical login. Locking, losing the parent, sleep and end-of-file end the session. It checks the session again before writes. There is no persistent root service. Checks at discrete times cannot prevent every race.

New controls and restrictions are detailed in docs/Architecture.md, docs/Providers.md and docs/Limits.md. Only an identified Linux class device can receive the documented typed values. Power service changes target a verified owner on the system bus. The static vendor registry can narrow access only. Neither configuration nor the compatibility database supplies privileged operations.

A pre-existing V1 executable may remain usable only with the exact original policy, PHN16-71 and verified module configuration. V1 uses its existing wire format. Its desktop checks are repeated before each operation. V1 lacks the new privileged defenses and must never be newly installed as a fallback. New installations should use the reviewed current helper only.

Normal exit can return unchanged, Vane-applied fan targets to firmware control when explicitly enabled. The desktop rechecks power, hardware, service conflicts, session identity and targets. V5 independently checks the last confirmed fan request, power and driver targets again before writing. V1 cannot make that final conditional check. A concurrent external change may race the last check, especially on V1. Leave this option disabled if another controller is in use. Exit never authenticates. Changes may persist on lock, suspend, crashes, failed writes or power loss. Terminal commands are independent and are never reverted by Vane. Presets do not auto-run and are not atomic. Local diagnostic export uses allowlisted fields, excludes free-form identifiers and refuses overwrite.

## Boundaries and checks

The session trusts the local desktop account and the code it runs. Another process controlling that account or an already compromised GUI could act through an unlocked session within the supported operation set. Desktop state is checked at discrete times. Lock the controls before leaving Vane unattended. The Advanced settings terminal fallback is separate from the session. It requires manual execution and normal system sudo authorization.

Tests use disposable device trees, simulated write functions, real anonymous pipes, simulated authentication outcomes, and GTK on a private display. The tests do not authorize or perform changes on real hardware. They cover session teardown, authorization errors, inactive sessions, request framing, malformed values, symlinks, profile selection, readback failure, keyboard inputs and fan confirmation. This is a source review and functional test suite, not an independent security certification.

## Privacy

Vane has no automatic telemetry, remote diagnostic uploads or runtime code downloads. Opening an external link uses your browser. Preferences are stored locally. Charts stay in memory. Inspect the local report preview before saving. Review screenshots separately before sharing.

Automatic cooling is recommended. Driver confirmation may mean only a cached target. Changes in a preset are sequential and earlier changes may remain after failure. Locking or removing Vane does not undo hardware changes.

## External interfaces

- [PolicyKit pkexec](https://polkit.pages.freedesktop.org/polkit/pkexec.1.html)
- [systemd login1](https://www.freedesktop.org/software/systemd/man/latest/org.freedesktop.login1.html)
- [Linux platform profiles](https://docs.kernel.org/userspace-api/sysfs-platform_profile.html)
- [Linuwu-Sense](https://github.com/0x7375646F/Linuwu-Sense) is a separate GPLv3 driver dependency. Vane distributes no driver sources, binaries or proprietary Acer assets.
