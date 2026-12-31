# Standard keyboard and charging controls

Vane reads Linux class devices and resolves each class link to a concrete kernel device. The helper independently rediscovers the device from a closed operation name, checks the expected starting value and supported choices, and checks the result with a fresh discovery. The IPC message carries no path. An unexpected result, including rounded charge limits, stops the operation and reports the observed value when possible. Recheck the page before retrying. No change is automatically reversed.

## Keyboard

A single unambiguous platform LED ending in `:kbd_backlight` can use the [Linux LED class](https://docs.kernel.org/leds/leds-class.html). The device must be bound to a platform driver. Brightness uses native integers from zero through max_brightness, capped at 255. Zero requests off. A maximum of one means off and on only. An active trigger, multicolor attributes, or multiple matching endpoints disable writes. Acer controls stay with the reviewed Acer backend.

## Battery

Vane restricts charging controls to a single present system BAT0 on PNP0C0A:00 with a bound ACPI battery driver, matching DMI vendor and a single reviewed live platform provider. Multiple batteries remain monitor-only because some firmware shares one control across packs. The [Linux power-supply ABI](https://github.com/torvalds/linux/blob/master/Documentation/ABI/testing/sysfs-class-power#L329-L407) distinguishes percentage thresholds from current limits. Vane never sets charging current. Only one threshold changes at a time, in one-point increments. Limits depend on the current opposite threshold. Choose the appropriate order to preserve the gap.

| Provider | Controls and constraints |
|---|---|
| [Lenovo ThinkPad ACPI](https://github.com/torvalds/linux/blob/master/drivers/platform/x86/lenovo/thinkpad_acpi.c#L9379-L9409) | Start 0–99%, end 1–100%. Vane requires start below end. End 100% restores the driver's default end limit. |
| [Lenovo IdeaPad](https://github.com/torvalds/linux/blob/master/drivers/platform/x86/lenovo/ideapad-laptop.c#L2448-L2483) | Requires VPC2004:00 and charge_types. Standard requests regular charging. Long_Life requests firmware conservation without promising a specific limit. Legacy conservation_mode is deprecated. |
| [Dell laptop](https://github.com/torvalds/linux/blob/master/drivers/platform/x86/dell/dell-laptop.c#L2138-L2208) | Start 50–95%, end 55–100%, minimum separation five points. Edit limits only with Custom active. Other advertised options include Standard, Adaptive and Trickle (primarily AC use). |
| [ASUS WMI in Linux 7.0](https://github.com/torvalds/linux/blob/v7.0/drivers/platform/x86/asus-wmi.c#L1428-L1485) | Read-only. Threshold readback is cached and cannot confirm the firmware value. |

Each mode list must have one bracketed current selection and known tokens. Fast charging is excluded from these controls. A current Fast selection requires using the existing system tools to leave that mode first. Missing, conflicting, stale and unrecognized providers are read-only. Coverage is synthetic, with no claim of physical verification for these controls.
