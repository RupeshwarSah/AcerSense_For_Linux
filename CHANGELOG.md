# Vane changelog

## 5.0.0 — First public release

- Added a session history page with charts for available CPU, GPU, memory, battery and fan readings. Pause stops polling and locks hardware controls.
- Added named presets with a review step, current hardware checks and a result for each confirmed change. Presets never run on startup.
- Added separate Hardware and Diagnostics pages, a local report preview and security details in Settings.
- Added optional restoration of automatic cooling when closing Vane normally. This requires an unlocked session, unchanged targets applied by Vane and the same power source.
- Strengthened helper session checks, message validation, request limits and device verification.
- Added separate Debian packages for the desktop and optional privileged helper, plus release checksums and software inventories.

See [installation](docs/Installation.md), [usage](docs/Using-Vane.md) and [hardware limitations](docs/Providers.md).

## Earlier development milestones

These milestones describe the project's evolution. Use the current release for hardware control. Older helpers lack current validation, and early profile mappings could select unintended high-power modes on some systems.

### V4 — Manufacturer discovery

Added ASUS, Lenovo, Dell, HP, MSI and Framework probes and guidance. Added conflict checks for known external managers. Restricted profile changes on systems where Performance can engage Alienware G-Mode or HP Turbo.

### V3 — Generic Linux interfaces

Expanded processor, hybrid graphics, memory and multi-battery monitoring. Added supported keyboard brightness and charge controls, plus power profile service selection. Adapted the interface to the sensors and controls available.

### V2 — Acer compatibility

Introduced per-feature hardware discovery, exact Predator and Nitro model checks, driver revision checks and a compatibility database. Added driver diagnostics and independent helper checks.

### V1 — Session controls

Added an optional PolicyKit helper, live CPU and GPU telemetry, history charts, supported four-zone keyboard lighting, charging protection and persistent preferences.

### V0 — First prototype

Introduced the GTK desktop, system profiles, fan RPM readings and a terminal command preview for supported fan targets.
