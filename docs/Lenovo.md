# Lenovo support in V4

Fixture coverage includes ThinkPad, Yoga with IdeaPad ACPI, and a Legion controller. No Lenovo laptop has been physically tested. Family labels are informational. Driver discovery resolves platform links and checks the live module when present. A built-in binding can be reported without granting control. The generic providers separately check each interface and the helper validates changes.

| Evidence | Vane behavior |
| --- | --- |
| [ThinkPad ACPI driver guide](https://docs.kernel.org/admin-guide/laptops/thinkpad-acpi.html) and [Linux v7.0 ThinkPad ACPI 0.26](https://github.com/torvalds/linux/blob/v7.0/drivers/platform/x86/lenovo/thinkpad_acpi.c) | Reports exposed hwmon sensors. Eligible single-pack systems can change charge thresholds under the restrictions in Limits.md. The optional direct fan mode stays disabled. |
| [Linux v7.0 IdeaPad driver](https://github.com/torvalds/linux/blob/v7.0/drivers/platform/x86/lenovo/ideapad-laptop.c) | IdeaPad, Yoga and other models can share the same binding. Conservation uses enumerated charging choices. Vane skips the deprecated conservation attribute. |
| [Linux profile ABI](https://docs.kernel.org/userspace-api/sysfs-platform_profile.html) and [LED class](https://docs.kernel.org/leds/leds-class.html) | The shared backends can expose supported profiles and unambiguous keyboard brightness. A series name alone enables neither. |
| [LenovoLegionLinux v0.2.0 release](https://github.com/johnfanv2/LenovoLegionLinux/releases/tag/v0.2.0) and [upstream driver](https://github.com/johnfanv2/LenovoLegionLinux/blob/main/kernel_module/legion-laptop.c) | Research only. This separate GPL-2.0 project has model-specific interfaces and fan curves. Vane treats its module as a possible controller conflict. No direct fan modes, EC access, module deployment or utility invocation. |

The Linux sources are technical references. No external project code is bundled or executed by this adapter. Use the distribution kernel and its standard interfaces. Missing sensors or controls can reflect firmware restrictions. Do not enable experimental module parameters for Vane.
