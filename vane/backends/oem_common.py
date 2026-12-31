"""Read-only evidence from kernel bus links."""


def bound(root, *names):
    found = []
    for name in names:
        for bus in ("platform", "wmi"):
            base = root / "bus" / bus / "drivers" / name
            try:
                if not base.is_dir() or base.resolve(strict=True) != base:
                    continue
                for entry in base.iterdir():
                    if entry.name == "module" or not entry.is_symlink():
                        continue
                    try:
                        dev = entry.resolve(strict=True)
                        if (dev.is_relative_to(root / "devices") and dev.name == entry.name
                                and (dev / "driver").is_symlink()
                                and (dev / "driver").resolve(strict=True) == base):
                            found.append(name)
                            break
                    except (OSError, RuntimeError):
                        continue
            except (OSError, RuntimeError):
                continue
            if name in found:
                break
    return tuple(found)


def profile(root, read, name):
    return any(read(p) == name for p in
               (root / "class/platform-profile").glob("platform-profile*/name"))


def sensors(root, read, chip):
    return any(read(p / "name") == chip and any(p.glob("fan[0-9]*_input"))
               for p in (root / "class/hwmon").glob("hwmon*"))
