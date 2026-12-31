# Vane architecture

Vane separates sensor readings, hardware capabilities and authorization. A laptop can report a sensor without exposing a matching control. A detected control still needs a valid session before Vane can apply a change through its helper.

## Read path

The GTK application schedules collection on a worker thread. The desktop combines the static [backend registry](../vane/backends/registry.py) with independent CPU, graphics, fan, battery and keyboard readers. It updates widgets on the GTK main loop. Missing readings leave gaps in session history. History has a 15-minute retention window and a separate sample count limit.

The registry records a provider and access level for each feature. Conflicting providers can disable a feature for the current discovery cycle. Vendor probes can restrict controls and show guidance. The [compatibility database](compatibility.json) describes evidence and limitations. Editing it cannot grant access. See [sensor semantics](Sensors.md), [platform support](Providers.md) and [charging and keyboard controls](Limits.md).

## Change path

1. The desktop checks the requested operation against the detected interfaces and session state. A profile click can act immediately. Fan targets require Apply. Combined presets require a separate review.
2. PolicyKit authenticates the administrator when starting a new session. The normal-user desktop and the separately installed helper exchange bounded messages over private pipes.
3. The V5 helper validates the operation and its fields independently, rechecks the graphical session and relevant hardware, then targets a fixed Linux interface or a verified system bus service.
4. The helper checks the reported result. If lighting readback is unavailable, the UI distinguishes submission from confirmation. A preset stops after an unconfirmed step. Earlier steps can remain in effect.

The terminal fan preview is a separate, manual route. It does not share session authorization or automatic exit restoration. See [security boundaries](../SECURITY.md) before using either route.

## Selecting a profile provider

On eligible non-Acer systems, Vane prefers an active [power profiles service](https://upower.pages.freedesktop.org/power-profiles-daemon/gdbus-org.freedesktop.UPower.PowerProfiles.html). It verifies the service owner and checks for competing managers and profile holds. Without an active provider, a supported [Linux platform profile](https://docs.kernel.org/userspace-api/sysfs-platform_profile.html) interface can supply the choices. Vane never changes another service's configuration. External changes appear on refresh without Vane automatically reapplying its previous settings.

## Acer controller contract

The [Acer backend](../vane/backends/acer.py) checks exact DMI vendor and model, a live bound Linuwu-Sense module, reviewed revision, default parameters and a matching interface group. Each feature requires its own evidence. A different `srcversion` disables Acer controls even if the driver has a familiar name. That value identifies a build but cannot authenticate its source. Mainline Acer WMI can still supply monitoring.

| Interface | Selection and interpretation |
| --- | --- |
| Fan targets | The reviewed Linuwu-Sense V4 interface takes CPU then GPU percentages. Zero delegates that channel to firmware. Readback is a cached target. Tachometers report actual RPM. |
| Profiles | A single verified Acer provider is required. Performance maps to `balanced-performance` because the raw `performance` token can engage Turbo. Quiet and Performance require AC. Quiet may reset fan targets. |
| Battery | The supported limiter toggles a fixed 80% policy. |
| RGB | Four-zone controls require PHN16-71 or PHIN16-71 and the corresponding interfaces. |

The desktop recognizes an existing, precisely matched V1 helper only on a restricted PHN16-71 configuration. Desktop checks cannot add the V5 helper's protections to that executable. Use the current helper for new installations.

## Local data

Preferences use a versioned JSON schema. Existing settings can load with no saved groups and exit restoration disabled. Saved groups are validated at load, review and application. Diagnostic export builds a separate field list and never serializes the whole desktop state. See [Using Vane](Using-Vane.md) and [installation and removal](Installation.md).
