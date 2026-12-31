# Using Vane

## First launch

1. Launch **Vane** from the application menu, run `vane` after installing the desktop package, or open a terminal in the extracted or cloned folder and run `./run.sh`. Always use your normal desktop account.
2. Start with **Overview**. Expand **Core temperatures** and **Sensor details** where available. Storage refers to the root filesystem. A dash means a reliable value is unavailable. An inactive GPU can have missing readings while it sleeps.
3. Open **Hardware**. The monitoring and control lists are separate. For example, a laptop may report fan RPM while firmware retains exclusive control of fan speed. Check **Diagnostics** for driver and service conflicts.
4. You can monitor without administrator access. If a compatible helper is already installed and Vane requests authentication, cancel to stay locked. To suppress future prompts, turn off **Settings → Security → Request authentication on startup**.

To change a supported setting, follow the [helper installation guide](Installation.md) for your installation method. Check **Settings → Security**, choose **Unlock**, and authenticate in the desktop's PolicyKit prompt. Each new session requires authentication. Use **Lock controls** when finished.

## Profiles and cooling

A **system profile** changes the laptop's power and thermal policy. A **fan mode** specifies who controls cooling and, where supported, which fan targets to request.

On **Overview**, selecting an available profile while unlocked sends the request immediately. On the reviewed Acer interface, **Quiet** and **Performance** require AC power. Quiet may restore automatic cooling. Vane selects the Acer driver's `balanced-performance` value for Performance and excludes Turbo. Other systems may offer fewer profiles.

On **Cooling**, selecting a fan mode prepares a change. Review the targets, then choose **Apply**. The mode shortcuts on Overview also prepare a change.

| Fan mode | Behavior on the supported Acer controller |
| --- | --- |
| Automatic | Returns both channels to firmware control. Choose this if unsure. |
| Custom | Set CPU and GPU targets independently. A target of 0 delegates that channel to firmware on this interface only. |
| High | Requests 100% on both channels. Expect more noise. |

**RPM is measured speed.** A target percentage is a driver setting. A confirmed target cannot guarantee a particular RPM or sufficient cooling. Fixed targets below 40% require additional confirmation. Monitor temperature and RPM, and return to Automatic if uncertain.

**Settings → Advanced settings** offers a command preview when a supported controller is available. **Copy command** copies the preview. **Run in terminal** waits for Enter. Cancel with Ctrl+C. An edited line is rejected by that prompt. Manual commands use the terminal's own authorization, bypass the helper's session checks and are outside Vane's exit restoration. Avoid reusing old commands after hardware, driver or power changes.

## Keyboard and battery

- **Keyboard** offers brightness or supported four-zone lighting. For four-zone hardware, choose an effect, adjust the preview and select **Apply lighting**. **Save preview** stores a color preset locally. Loading it changes the preview. A submitted effect without readback still needs a visual check.
- **Battery** shows available pack readings. Health compares full-charge capacity with design capacity. Additional batteries appear on Overview. On supported Acer hardware, toggling **Limit charging to 80%** requests the change immediately. Other drivers may offer charge modes or thresholds with separate Apply buttons. Adjust one threshold at a time and check the reported result. See [supported limits](Limits.md).

## History and presets

**History** plots the last 1, 5 or 15 minutes. Gaps indicate missing readings. The header's pause button locks controls and pauses monitoring. Resume to refresh the readings. Session graphs clear when the application closes. Settings offers 1, 2, 5 or 10 second refresh intervals, Celsius or Fahrenheit, and System, Light or Dark themes.

To save a group of settings, open **Presets**, enter a unique name and select at least one change. For example, select **Balanced** and **Automatic** where available. Leave other fields at **Keep unchanged**. Choose **Save preset**. Vane stores up to 16 groups locally.

- **Use Cooling targets** captures the targets prepared on Cooling. Presets allow automatic control or fixed targets of at least 40%. A Quiet preset cannot include fixed fan targets.
- **Use current lighting** captures the reported lighting or brightness. Apply a keyboard preview first if you want to capture it.
- Choose **Review** to inspect the proposed changes. Unlock first if you want to select **Apply preset**. Vane processes the selected profile, battery protection, lighting and cooling in that order. If a step fails or cannot be confirmed, earlier changes may remain. Check the reported results before retrying.

No preset runs automatically at launch. Preferences and saved presets normally live in `~/.config/vane/preferences.json`. An absolute `XDG_CONFIG_HOME` replaces the `~/.config` prefix.

## Before closing or sharing a report

Locking or closing Vane can leave hardware settings in effect. To explicitly restore firmware cooling, choose **Cooling → Automatic → Apply** while unlocked and check the driver target before locking.

**Restore automatic fans on normal exit** in Settings is optional and off by default. It applies only to unchanged fan targets set by Vane in the same unlocked session on the same power source. It cannot guarantee restoration after a lock, crash, suspend or power loss. Leave it off if another tool manages cooling.

**Diagnostics** separates on-screen notices from the local JSON report. Review the preview and choose **Save report…** with a new filename in a local folder. Vane never uploads the report. Inspect any screenshots and text separately before sharing them.
