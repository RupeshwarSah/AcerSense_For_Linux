#!/usr/bin/python3 -IB
"""Build unsigned Vane desktop and helper Debian packages without installing them."""
import argparse
import ast
import hashlib
import io
import os
from pathlib import Path
import stat
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = "5.0.0"
RELEASE = VERSION + "-1"
DPKG = "/usr/bin/dpkg-deb"
POLICY = "dev.vane.Vane.policy"
EPOCH = 1767225600  # Stable package metadata, independent of checkout and time zone.
DEPEND = "python3 (>= 3.10), python3-gi, gir1.2-glib-2.0"
MAINTAINER = "RupeshwarSah <157040413+RupeshwarSah@users.noreply.github.com>"
HOMEPAGE = "https://github.com/RupeshwarSah/AcerSense_For_Linux"
# Include only reviewed runtime files. A new module must be added explicitly.
APP = (
    "__init__.py", "__main__.py", "adaptive.py", "art.py", "config.py",
    "dashboard.py", "diagnostics.py", "fans.py", "hardware.py", "keyboard.py",
    "keyboard_ui.py", "monitor.py", "preset_ui.py", "presets.py", "session.py",
    "terminal.py", "theme.css", "trends.py", "ui.py", "vane.svg", "widgets.py",
)
BACKENDS = (
    "__init__.py", "acer.py", "asus.py", "compute.py", "dell.py", "framework.py",
    "hp.py", "lenovo.py", "limits.py", "msi.py", "oem_common.py", "power.py",
    "registry.py", "vendor.py",
)
HEADERS = {
    "vane": f"""Depends: {DEPEND}, python3-cairo, gir1.2-graphene-1.0, gir1.2-pango-1.0, gir1.2-gtk-4.0 (>= 4.8)
Suggests: vane-helper (= {RELEASE})
Description: GTK dashboard for Linux laptop monitoring and hardware controls
 Inspect available CPU, graphics, fan and battery readings as a desktop user.
 The optional vane-helper package enables authenticated changes on supported
 hardware.""",
    "vane-helper": f"""Depends: vane (= {RELEASE}), {DEPEND}, pkexec, polkitd, dbus, systemd
Description: PolicyKit helper for supported Vane hardware controls
 Authorize a restricted set of hardware changes for a Vane desktop session.
 Check for manually installed copies of the helper and policy before installing
 this package.""",
}


def read(name):
    source = ROOT / name
    if not source.is_file() or source.resolve(strict=True) != source:
        raise ValueError(f"Expected a regular, unlinked input: {name}")
    return source.read_bytes()


def literal(code, name):
    for item in ast.parse(code).body:
        if isinstance(item, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == name for t in item.targets):
            return ast.literal_eval(item.value)
    raise ValueError(f"Missing constant {name}")


def inputs():
    """Capture the same verified bytes for the desktop reference and helper."""
    if literal(read("vane/__init__.py"), "__version__") != VERSION:
        raise ValueError("Unexpected release version")
    setup = read("setup-helper.py")
    helper = read("helper/control.py")
    policy = read("helper/" + POLICY)
    expected = {"control.py": hashlib.sha256(helper).hexdigest(),
                POLICY: hashlib.sha256(policy).hexdigest()}
    if literal(setup, "DIGESTS") != expected:
        raise ValueError("Unreviewed helper or policy contents")
    copyright_data = read("docs/Attribution.md") + b"\n\n" + read("LICENSE")
    desktop = {"usr/bin/vane": (read("packaging/vane"), 0o755),
               "usr/share/applications/dev.vane.Vane.desktop":
                   (read("packaging/dev.vane.Vane.desktop"), 0o644),
               "usr/share/icons/hicolor/scalable/apps/dev.vane.Vane.svg":
                   (read("vane/vane.svg"), 0o644),
               "usr/share/vane/setup-helper.py": (setup, 0o755),
               "usr/share/vane/helper/control.py": (helper, 0o644),
               "usr/share/vane/helper/" + POLICY: (policy, 0o644),
               "usr/share/doc/vane/SECURITY.md": (read("SECURITY.md"), 0o644),
               "usr/share/doc/vane/copyright": (copyright_data, 0o644)}
    for doc in ("ASUS.md", "Architecture.md", "Brands.md", "Dependencies.md", "Installation.md",
                "Lenovo.md", "Limits.md", "Providers.md", "Sensors.md", "Using-Vane.md", "Performance.md", "compatibility.json"):
        desktop["usr/share/doc/vane/" + doc] = read("docs/" + doc), 0o644
    for folder, files in (("vane", APP), ("vane/backends", BACKENDS)):
        for filename in files:
            name = folder + "/" + filename
            desktop["usr/share/vane/" + name] = read(name), 0o644
    return {"vane": desktop, "vane-helper": {
        "usr/share/doc/vane-helper/copyright": (copyright_data, 0o644),
        "usr/libexec/vane-helper": (helper, 0o755),
        "usr/share/polkit-1/actions/" + POLICY: (policy, 0o644)}}


def stage(directory, name, files):
    metadata = f"""Package: {name}
Version: {RELEASE}
Architecture: all
Section: utils
Priority: optional
Maintainer: {MAINTAINER}
Homepage: {HOMEPAGE}
Installed-Size: {sum((len(data) + 1023) // 1024 for data, _ in files.values())}
{HEADERS[name]}
"""
    directory.mkdir()
    for rel, (data, mode) in {**files, "DEBIAN/control": (metadata.encode(), 0o644)}.items():
        path = directory / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as handle:
            handle.write(data)
        path.chmod(mode)
    for path in [directory, *directory.rglob("*")]:
        if path.is_dir():
            path.chmod(0o755)
        os.utime(path, (EPOCH, EPOCH))
    return metadata.encode()


def verify(binary, payload, metadata, env):
    """Validate both tar streams without extracting or executing any member."""
    for option, expected in (("--ctrl-tarfile", {"control": (metadata, 0o644)}),
                             ("--fsys-tarfile", payload)):
        raw = subprocess.check_output([DPKG, option, binary], env=env)
        paths = set()
        directories = {str(p) for name in expected for p in Path(name).parents}
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
            for member in archive:
                name = member.name.removeprefix("./") or "."
                if (name in paths or member.uid or member.gid or member.mtime != EPOCH
                        or not (member.isfile() or member.isdir())):
                    raise ValueError(f"Unexpected archive member: {name}")
                paths.add(name)
                if member.isdir():
                    if name not in directories or member.mode != 0o755:
                        raise ValueError(f"Unexpected directory: {name}")
                elif (name not in expected or member.mode != expected[name][1]
                      or archive.extractfile(member).read() != expected[name][0]):
                    raise ValueError(f"Unexpected payload: {name}")
        if not set(expected).issubset(paths):
            raise ValueError("Missing package files")


def build(output):
    if os.geteuid() == 0:
        raise SystemExit("Build packages as a normal user.")
    files = inputs()
    output.mkdir(parents=True, exist_ok=True)
    if output.is_symlink() or not output.is_dir():
        raise ValueError("Expected an ordinary output directory")
    destinations = {name: output / f"{name}_{RELEASE}_all.deb" for name in files}
    for target in destinations.values():
        if os.path.lexists(target) and not stat.S_ISREG(target.lstat().st_mode):
            raise ValueError("Refusing to replace a link or special file")
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        stage_root = Path(tmp).resolve()
        env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC",
               "SOURCE_DATE_EPOCH": str(EPOCH), "TMPDIR": str(stage_root)}
        for name, payload in files.items():
            directory = stage_root / name
            metadata = stage(directory, name, payload)
            binary = stage_root / destinations[name].name
            subprocess.run([DPKG, "--root-owner-group", "--threads-max=1", "-Zgzip", "-z9",
                            "--build", directory, binary], check=True, env=env)
            subprocess.run([DPKG, "--info", binary], check=True, env=env, stdout=subprocess.DEVNULL)
            verify(binary, payload, metadata, env)
            binary.chmod(0o644)
        for target in destinations.values():
            os.replace(stage_root / target.name, target)
    return destinations


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    for package in build(parser.parse_args().output).values():
        print(hashlib.sha256(package.read_bytes()).hexdigest(), package)
