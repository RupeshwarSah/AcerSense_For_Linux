"""Named hardware changes. Config data is never sent directly to the helper."""
from . import hardware, keyboard

LIMIT = 16


def valid(item):
    if type(item) is not dict or not item or set(item) - {"profile", "fan", "battery", "lighting", "brightness"}:
        return False
    if "profile" in item and item["profile"] not in hardware.MODES:
        return False
    if "battery" in item and type(item["battery"]) is not bool:
        return False
    if "fan" in item:
        pair = item["fan"]
        if (type(pair) is not list or len(pair) != 2 or
                not all(type(n) is int and (n == 0 or 40 <= n <= 100) for n in pair)):
            return False
        if item.get("profile") == "Quiet" and any(pair):
            return False
    if "lighting" in item and not keyboard.valid_preset(item["lighting"]):
        return False
    if "brightness" in item and ("lighting" in item or type(item["brightness"]) is not int
                                 or not 0 <= item["brightness"] <= 255):
        return False
    return True


def clean(data):
    out = {}
    if type(data) is dict:
        for name, item in data.items():
            if (type(name) is str and name.isprintable() and 1 <= len(name) <= 32
                    and name == name.strip() and valid(item)):
                out[name] = item
                if len(out) == LIMIT:
                    break
    return out


def plan(item, state):
    if not valid(item) or not state.report:
        raise ValueError("Check the preset. Quiet requires automatic fans. Fixed targets must be at least 40%.")
    actions = []
    if "profile" in item:
        name = item["profile"]
        note = " · may reset cooling to automatic" if state.acer and name == "Quiet" else ""
        actions.append((f"Profile  ·  {name}{note}", hardware.profile_request(state, name)))
    if "battery" in item:
        if state.limiter is None:
            raise ValueError("Battery protection unavailable.")
        actions.append(("80% limit  ·  " + ("On" if item["battery"] else "Off"),
                        dict(op="battery", enabled=item["battery"])))
    if "lighting" in item:
        data = item["lighting"]
        if data["op"] == "zones":
            text = "Zones  ·  " + "  ".join("#" + x for x in data["colors"]) + f"  ·  {data['brightness']}%"
        else:
            mode, speed, level, direction, *rgb = data["values"]
            text = f"{keyboard.EFFECTS[mode]}  ·  {level}%  ·  #{bytes(rgb).hex()}  ·  Speed {speed}  ·  Direction {direction}"
        actions.append((text, data.copy()))
    if "brightness" in item:
        level = item["brightness"]
        led = next((c for c in state.report.extras.get("controls", ()) if c.op == "brightness"), None)
        if led is None or level not in led.choices:
            raise ValueError("This keyboard brightness is unavailable.")
        actions.append((f"Keyboard brightness  ·  {level}", led.request(level)))
    if "fan" in item:
        a, b = item["fan"]
        if not state.controller or state.applied is None:
            raise ValueError("No verified fan targets.")
        values = [f"{n}%" if n else "Auto" for n in (a, b)]
        actions.append((f"Fans  ·  CPU {values[0]}  ·  GPU {values[1]}",
                        dict(op="fan", cpu=a, gpu=b, confirmed=False)))
    for _, request in actions:
        key = request["op"]
        if not state.report.permits("profile" if key == "service_profile" else key):
            raise ValueError("Unavailable control. Check Hardware before applying.")
    return actions


def restorable(saved, state):
    return bool(saved and state and state.controller and state.ac is not None and
                saved == (state.controller, state.ac, state.applied) and
                state.applied and any(state.applied) and state.report and state.report.permits("fan"))
