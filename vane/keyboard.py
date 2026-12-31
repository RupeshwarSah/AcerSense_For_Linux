"""Unprivileged Linuwu-Sense keyboard discovery and draft validation.

The helper checks the protocol independently. These routines never write sysfs.
"""

from dataclasses import dataclass
from pathlib import Path
import re

from .hardware import ACER, read

EFFECTS = ("Static", "Breathing", "Neon", "Wave", "Shifting", "Zoom", "Meteor", "Twinkling")
SWATCHES = {
    "Ice Blue": "60dfff", "Predator Red": "ff334c", "Ocean": "1876ff",
    "Purple": "b363ff", "Green": "38e398", "White": "ffffff",
}
MAX_PRESETS = 24
HEX = re.compile(r"[0-9a-f]{6}")


def hex_color(text):
    """Normalize a user-entered RGB color. Alpha is not supported by the driver."""
    if isinstance(text, str):
        color = text.strip().removeprefix("#").lower()
        if HEX.fullmatch(color):
            return color
    return None


def valid_effect(values):
    if type(values) is not list or len(values) != 7 or any(type(n) is not int for n in values):
        return False
    mode, speed, brightness, direction, *rgb = values
    # In this driver's PHN16-71 branch, breathing discards speed, Neon and
    # Wave discard the supplied color, and only Wave and Shifting use direction.
    return (1 <= mode <= 7 and 0 <= speed <= 9 and (mode != 1 or speed == 0)
            and 0 <= brightness <= 100
            and (direction in (1, 2) if mode in (3, 4) else direction == 0)
            and all(0 <= n <= 255 for n in rgb)
            and (mode not in (2, 3) or not any(rgb)))


def valid_preset(request):
    if type(request) is not dict:
        return False
    if request.get("op") == "effect" and set(request) == {"op", "values"}:
        return valid_effect(request["values"])
    if request.get("op") != "zones" or set(request) != {"op", "colors", "brightness"}:
        return False
    colors = request["colors"]
    brightness = request["brightness"]
    return (type(colors) is list and len(colors) == 4
            and all(type(s) is str and HEX.fullmatch(s) for s in colors)
            and type(brightness) is int and 0 <= brightness <= 100)


def clean_presets(value):
    result = {}
    if isinstance(value, dict):
        for name, draft in value.items():
            if (isinstance(name, str) and 1 <= len(name) <= 24 and name == name.strip()
                    and name.isprintable() and valid_preset(draft)):
                result[name] = draft
                if len(result) >= MAX_PRESETS:
                    break
    return result


@dataclass(frozen=True)
class KeyboardState:
    verified: bool = False
    zones_available: bool = False
    effects_available: bool = False
    colors: tuple[str, ...] | None = None
    brightness: int | None = None
    effect: tuple[int, ...] | None = None
    timeout: bool | None = None

    @property
    def supported(self):
        return self.verified and (self.zones_available or self.effects_available)

    @property
    def current(self):
        """Prefer an active dynamic effect over the stored static zone values."""
        if self.effect and self.effect[0] != 0:
            request = {"op": "effect", "values": list(self.effect)}
            return request if valid_preset(request) else None
        if self.effects_available and self.effect is None:
            # Stored zone colors alone cannot tell us the active effect.
            return None
        if self.colors is not None and self.brightness is not None:
            return {"op": "zones", "colors": list(self.colors), "brightness": self.brightness}
        return None


def read_keyboard(root=Path("/sys")):
    platform = root / ACER
    dmi = root / "class/dmi/id"
    keys = platform / "four_zoned_kb"
    zones = keys / "per_zone_mode"
    effects = keys / "four_zone_mode"
    # Other model quirks in Linuwu-Sense use HID or scaled brightness.
    # Their capabilities and readback cannot be inferred from the filenames.
    try:
        active = (platform / "driver/module").resolve(strict=True) == root / "module/linuwu_sense"
    except (OSError, RuntimeError):
        active = False
    active = active and read(root / "module/linuwu_sense/initstate") == "live"
    status = None
    if active:
        for group in ("predator_sense", "nitro_sense"):
            path = platform / group / "backlight_timeout"
            if path.is_file():
                status = {"0": False, "1": True}.get(read(path))
                break
    verified = (active and read(dmi / "sys_vendor") == "Acer"
                and read(dmi / "product_name") in ("Predator PHN16-71", "Predator PHIN16-71"))
    if not verified:
        return KeyboardState(False, zones.is_file(), effects.is_file(), timeout=status)

    colors = brightness = effect = None
    raw = read(zones).lower()
    if re.fullmatch(r"(?:[0-9a-f]{6},){4}[0-9]{1,3}", raw):
        *parts, level = raw.split(",")
        if int(level) <= 100:
            colors, brightness = tuple(parts), int(level)

    raw = read(effects)
    if re.fullmatch(r"[0-7],[0-9],[0-9]{1,3},[0-2](?:,[0-9]{1,3}){3}", raw):
        values = tuple(map(int, raw.split(",")))
        if values[2] <= 100 and max(values[4:]) <= 255:
            effect = values

    return KeyboardState(verified, zones.is_file(), effects.is_file(), colors,
                         brightness, effect, status)
