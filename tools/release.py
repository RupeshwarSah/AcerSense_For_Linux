"""Build and compare the public source archive against a reviewed Git revision."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import stat
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "Vane-v5.0.0/"
EXECUTABLES = {"run.sh", "setup-helper.py", "install-launcher.py", "packaging/build.py",
               "packaging/vane"}
# Intentionally enumerate distribution inputs. Review all additions before updating.
FILES = frozenset("""
.gitignore
CHANGELOG.md
LICENSE
README.md
SECURITY.md
docs/ASUS.md
docs/Architecture.md
docs/Attribution.md
docs/Brands.md
docs/Dependencies.md
docs/Installation.md
docs/Lenovo.md
docs/Limits.md
docs/Performance.md
docs/Providers.md
docs/Sensors.md
docs/Using-Vane.md
docs/assets/screenshots/Battery.png
docs/assets/screenshots/Cooling.png
docs/assets/screenshots/Diagnostics.png
docs/assets/screenshots/Hardware.png
docs/assets/screenshots/History.png
docs/assets/screenshots/Keyboard.png
docs/assets/screenshots/Overview.png
docs/assets/screenshots/Presets.png
docs/assets/screenshots/Settings.png
docs/compatibility.json
helper/control.py
helper/dev.vane.Vane.policy
install-launcher.py
packaging/build.py
packaging/dev.vane.Vane.desktop
packaging/vane
run.sh
setup-helper.py
tests/acer_fixture.py
tests/test_adaptive.py
tests/test_asus.py
tests/test_brands.py
tests/test_compute.py
tests/test_diagnostics.py
tests/test_hardening.py
tests/test_hardware.py
tests/test_helper.py
tests/test_keyboard.py
tests/test_lenovo.py
tests/test_limits.py
tests/test_monitor.py
tests/test_packaging.py
tests/test_power.py
tests/test_registry.py
tests/test_release.py
tests/test_restoration.py
tests/test_sbom.py
tests/test_terminal.py
tests/test_ui.py
tests/test_v1.py
tests/test_vendors.py
tests/test_workflows.py
tools/check.py
tools/history_bench.py
tools/measure.py
tools/release.py
tools/sbom.py
tools/test_gtk.py
tools/validate_sbom.py
vane/__init__.py
vane/__main__.py
vane/adaptive.py
vane/art.py
vane/backends/__init__.py
vane/backends/acer.py
vane/backends/asus.py
vane/backends/compute.py
vane/backends/dell.py
vane/backends/framework.py
vane/backends/hp.py
vane/backends/lenovo.py
vane/backends/limits.py
vane/backends/msi.py
vane/backends/oem_common.py
vane/backends/power.py
vane/backends/registry.py
vane/backends/vendor.py
vane/config.py
vane/dashboard.py
vane/diagnostics.py
vane/fans.py
vane/hardware.py
vane/keyboard.py
vane/keyboard_ui.py
vane/monitor.py
vane/preset_ui.py
vane/presets.py
vane/session.py
vane/terminal.py
vane/theme.css
vane/trends.py
vane/ui.py
vane/vane.svg
vane/widgets.py
""".split())


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


def mode(name):
    return stat.S_IFREG | (0o755 if name in EXECUTABLES else 0o644)


def revision():
    commit = git("rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    stamp = int(git("show", "-s", "--format=%ct", commit))
    items = {}
    for entry in git("ls-tree", "-rz", commit).split(b"\0"):
        if not entry:
            continue
        header, name = entry.decode().split("\t", 1)
        bits, kind, oid = header.split()
        if kind != "blob" or int(bits, 8) != mode(name) or name not in FILES:
            raise ValueError(f"Unexpected file or mode: {name}")
        items[name] = git("cat-file", "blob", oid)
    if set(items) != FILES:
        raise ValueError("Incomplete release tree")
    return datetime.fromtimestamp(stamp, timezone.utc).timetuple()[:6], items


def check(path, contents):
    expected = {PREFIX + name: (mode(name), data) for name, data in contents.items()}
    expected[PREFIX] = stat.S_IFDIR | 0o755, b""
    with zipfile.ZipFile(path) as archive:
        for entry in archive.infolist():
            name = entry.filename
            if name != entry.orig_filename or name not in expected:
                raise ValueError(f"Unexpected or duplicate entry: {name!r}")
            bits, data = expected.pop(name)
            if (entry.external_attr >> 16 != bits or entry.file_size != len(data)
                    or entry.extra or entry.comment or archive.read(entry) != data):
                raise ValueError(f"Invalid member: {name}")
        if expected or archive.comment:
            raise ValueError("Missing entries or unexpected archive comment")


def build(output):
    stamp, contents = revision()
    output.parent.mkdir(exist_ok=True, parents=True)
    with zipfile.ZipFile(output, "x") as archive:
        for name, data in [("", b""), *sorted(contents.items())]:
            info = zipfile.ZipInfo(PREFIX + name, stamp)
            info.create_system = 3
            info.external_attr = mode(name) << 16 if name else ((stat.S_IFDIR | 0o755) << 16) | 16
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    check(output, contents)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
