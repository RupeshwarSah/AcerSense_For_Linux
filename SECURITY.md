# Vane V1 security review

## Deployment

Vane is a normal desktop process. Only the installed helper runs as root. Review the checkout, including setup-helper.py, before installing or updating. The release digests detect accidental changes to the helper and policy. They do not authenticate the checkout or its publisher.

Run the following from a trusted checkout as your desktop user. Do not prefix any command with sudo.

| Command | Purpose |
| --- | --- |
| ./setup-helper.py install | Install missing files and verify both, refusing different existing contents. |
| ./setup-helper.py verify | Check the file types, owners, modes, parent directories and contents without elevation. |
| ./setup-helper.py update | Replace changed files with this reviewed version and verify. |
| ./setup-helper.py remove | Remove the executable first, then its policy. |

Close other Vane windows before updating or removing the helper. Removing the executable cannot revoke an already running process. The installer refuses to run as root. It passes sealed, digest-checked bytes on a file descriptor to the system install program. PolicyKit authenticates individual file operations during setup. Cancellation may leave one file installed. Verify and repeat the setup command to complete it, or use remove.

| Installed file | Owner | Mode |
| --- | --- | --- |
| /usr/libexec/vane-helper | root:root | 0755 |
| /usr/share/polkit-1/actions/dev.vane.Vane.policy | root:root | 0644 |

The policy action dev.vane.Vane.control is bound to the exact helper path. It denies inactive and non-local sessions. Each new helper process requires administrator authentication through the desktop agent. There is no retained PolicyKit grant, daemon, socket listener, password handling, shell in the helper or sudoers rule. A sandbox with NoNewPrivs cannot elevate. Use the normal GNOME desktop session and its authentication agent.

## Session and operations

The unprivileged GUI checks the installed files before invoking pkexec. The isolated Python helper uses the system standard library and Ubuntu's system GI bindings. It rejects extra arguments, unexpected executable paths, unsafe ownership and non-pipe transports. It verifies the caller UID and parent PID and pins the caller's graphical display session via login1.

The helper polls a parent pidfd, both private pipe ends, and the active, local, unlocked and non-idle login. It checks the login every two seconds and before handling requests. It exits on a long scheduling gap. The GUI also closes the session on desktop lock, sleep, manual lock or exit. No command is queued for replay on unlock. Ending a session does not undo hardware changes or cancel a driver write already in progress.

A request is a single ASCII JSON line of at most 512 bytes including its newline. Only one request may be outstanding. Duplicate keys, extra arguments, unrecognized operations, paths, environment assignments, invalid integer types and out-of-range values are rejected. No arbitrary command or generic file API exists.

- Fans accept CPU then GPU integers in 0–100. Zero delegates to firmware. Fixed settings below 40 require a separate warning and explicit confirmation. That confirmation is a user safety measure, not an additional authorization boundary.
- Profiles are mapped from three names after checking driver choices and AC state. On Acer the raw performance value is never selected. The non-Acer fallback only sets a supported ActiveProfile through the system power service.
- Only the 80% limiter and backlight timeout accept Boolean values. The legacy PH315-52 limiter is excluded.
- Static colors and effects require the verified four-zone family. The helper enforces the mode-specific fields and hardware ranges. No per-key interface is assumed.

Direct writes use fixed canonical sysfs paths with no shell, creation or symlink following. The helper compares driver readback with the requested value and reports unavailable lighting readback separately. Driver readback is not proof of physical light output, fan RPM, or actual battery charging behavior.

## Boundaries and checks

The session trusts the local desktop account and the code it runs. Another process controlling that account or an already compromised GUI could act through an unlocked session within the supported operation set. Desktop state is checked at discrete times. Lock the controls before leaving Vane unattended. The Advanced settings terminal fallback is separate from the session. It requires manual execution and normal system sudo authorization.

Tests use disposable device trees, simulated write functions, real anonymous pipes, simulated authentication outcomes, and GTK on a private display. The tests do not authorize or perform changes on real hardware. They cover session teardown, authorization errors, inactive sessions, request framing, malformed values, symlinks, profile selection, readback failure, keyboard inputs and fan confirmation. This is a source review and functional test suite, not an independent security certification.

## External interfaces

- [PolicyKit pkexec](https://polkit.pages.freedesktop.org/polkit/pkexec.1.html)
- [systemd login1](https://www.freedesktop.org/software/systemd/man/latest/org.freedesktop.login1.html)
- [Linux platform profiles](https://docs.kernel.org/userspace-api/sysfs-platform_profile.html)
- [Linuwu-Sense](https://github.com/0x7375646F/Linuwu-Sense) is a separate GPLv3 driver dependency. Vane distributes no driver sources, binaries or proprietary Acer assets.
