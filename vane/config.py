"""Validated XDG preferences."""
import json
import os
from pathlib import Path
import tempfile
from .keyboard import clean_presets
from . import presets


def path():
    base = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    if not base.is_absolute():
        base = Path.home() / ".config"
    return base / "vane" / "preferences.json"


def clean(data):
    out = dict(version=1, theme="Dark", interval=2, unit="°C", startup=True,
               width=1110, height=805, maximized=False, custom=[50, 50], rgb={}, minutes=5,
               restore=False, workflows={})
    if type(data) is not dict or type(data.get("version")) is not int or data["version"] != 1:
        return out
    for key, choices in (("theme", ("Light", "Dark", "System")), ("unit", ("°C", "°F")),
                         ("interval", (1, 2, 5, 10)), ("minutes", (1, 5, 15)),
                         ("restore", (True, False)), ("startup", (True, False)), ("maximized", (True, False)),
                         ("width", range(920, 8193)), ("height", range(550, 4321))):
        if type(data.get(key)) is type(out[key]) and data[key] in choices:
            out[key] = data[key]
    pair = data.get("custom")
    if type(pair) is list and len(pair) == 2 and all(type(x) is int and 0 <= x <= 100 for x in pair):
        out["custom"] = pair.copy()
    out["workflows"] = presets.clean(data.get("workflows"))
    out["rgb"] = clean_presets(data.get("rgb"))
    return out


def load():
    try:
        import stat
        fd = os.open(path(), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            info = os.fstat(fd)
            if stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and info.st_size <= 65536:
                return clean(json.loads(f.read(65537)))
            return clean({})
    except (OSError, ValueError, RecursionError):
        return clean({})


def save(data):
    target = path()
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
        try:
            f.write(json.dumps(clean(data), indent=2).encode())
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, target)
        finally:
            Path(f.name).unlink(missing_ok=True)
