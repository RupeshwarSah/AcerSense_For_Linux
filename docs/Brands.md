# Dell, HP and MSI evidence

These probes use reciprocal kernel bus links to describe bound drivers. Model names never grant controls. Linux v7.0 is the source reference for this review. Actual support depends on live interfaces. All three families have synthetic coverage only.

## Dell

XPS, Inspiron, Latitude and Precision machines may expose [dell-laptop](https://github.com/torvalds/linux/blob/v7.0/drivers/platform/x86/dell/dell-laptop.c) battery or keyboard interfaces. See Limits.md for the separate eligibility rules. Vane reads [Dell SMM hwmon](https://docs.kernel.org/hwmon/dell-smm-hwmon.html) RPM and temperature interfaces where exposed. SMM commands, manual fan writes and firmware bypasses are excluded.

[Alienware WMAX](https://github.com/torvalds/linux/blob/v7.0/drivers/platform/x86/dell/alienware-wmi-wmax.c#L1207-L1277) can map the standard Performance choice to G-Mode. Alienware identification or WMAX evidence blocks both direct and service profile requests. This includes some Dell gaming machines without Alienware branding.

## HP

[HP WMI](https://github.com/torvalds/linux/blob/v7.0/drivers/platform/x86/hp/hp-wmi.c#L1459-L1497) implements board-specific Omen and Victus behavior. Some Omen paths set a Turbo flag for Performance. The conservative block covers Omen names and HP WMI evidence until a board-specific mapping has been reviewed. Vane still monitors available hwmon sensors. No private WMI calls.

## MSI

[MSI WMI platform](https://github.com/torvalds/linux/blob/v7.0/drivers/platform/x86/msi-wmi-platform.c#L168-L210) supplies up to four fan inputs. Firmware may omit readings. [MSI EC](https://github.com/torvalds/linux/blob/v7.0/drivers/platform/x86/msi-ec.c) detection is informational. The [community MSI EC project](https://github.com/MControlSuite/msi-ec) was consulted for compatibility context only. No community code is used. No raw EC access, debugfs control or experimental module is required. Only eligible standard keyboard brightness is offered. Proprietary multi-zone lighting remains unavailable.
