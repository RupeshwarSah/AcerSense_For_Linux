"""Generate an offline CycloneDX 1.6 sidecar from reviewed Vane release artifacts."""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 32 * 1024 * 1024
HELPER = {"linux", "python3", "python3-gi", "gir1.2-glib-2.0", "pkexec", "polkitd",
          "systemd", "dbus", "power-profiles-daemon"}


def prop(name, value):
    return {"name": "vane:" + name, "value": value}


def packages(helper_only):
    """Read external interfaces, without enumerating the build host."""
    text = (ROOT / "docs/Dependencies.md").read_text(encoding="utf-8")
    section = "required"
    for line in text.splitlines():
        if line.startswith("### Optional"):
            section = "optional"
        if line.startswith("### Development"):
            break
        if not line.startswith("| ["):
            continue
        _, project, names, usage, license_note, _ = map(str.strip, line.split("|"))
        urls = re.findall(r"\]\((https://[^)]+)\)", project)
        entries = re.findall(r"`([a-z0-9.+-]+)`", names)
        if not entries or len(entries) * 2 != names.count("`"):
            raise ValueError("Unrecognized package entry")
        for name in entries:
            if helper_only and name not in HELPER:
                continue
            kind = ("operating-system" if name == "linux" else
                    "library" if name.startswith(("lib", "gir", "python3-")) else "application")
            yield {"type": kind, "bom-ref": "external:" + name, "name": name,
                   "scope": "required" if helper_only and name != "power-profiles-daemon" else section,
                   "description": usage,
                   "properties": [prop("origin", "External Linux system interface"),
                                  prop("license-notes", license_note)],
                   "externalReferences": [{"type": "website", "url": u} for u in urls]}
    yield {"type": "library", "name": "Linuwu-Sense", "scope": "optional",
           "version": "4483b6c38b9bb963ac9ada9ca476578e0c63cc08", "bom-ref": "driver:linuwu-sense",
           "description": "External driver source reviewed for compatibility. No module is distributed.",
           "properties": [prop("license-notes", "GPLv3 repository, GPL-2.0-or-later driver file")],
           "externalReferences": [{"type": "vcs", "url": "https://github.com/0x7375646F/Linuwu-Sense"}]}


def hashes(data):
    return [{"alg": "SHA-256", "content": hashlib.sha256(data).hexdigest()}]


def members(path, artifact):
    if path.suffix == ".zip":
        with zipfile.ZipFile(io.BytesIO(artifact)) as archive:
            if sum(item.file_size for item in archive.infolist()) > LIMIT:
                raise ValueError("Unexpected source archive size")
            for item in archive.infolist():
                if stat.S_ISLNK(item.external_attr >> 16):
                    raise ValueError("Linked archive member")
                if not item.is_dir():
                    yield item.filename, archive.read(item)
    elif path.suffix == ".deb":
        for flag, prefix in (("--ctrl-tarfile", "DEBIAN/"), ("--fsys-tarfile", "")):
            # Only local, reviewed package builds. Pass the exact bytes we hashed.
            with tempfile.TemporaryFile() as f:
                f.write(artifact)
                f.seek(0)
                payload = subprocess.run(["/usr/bin/dpkg-deb", flag, "-"], stdin=f,
                                         stdout=subprocess.PIPE, check=True, timeout=20,
                                         env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}).stdout
            if len(payload) > LIMIT:
                raise ValueError("Unexpected package size")
            with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as archive:
                for member in archive:
                    if member.isdir():
                        continue
                    if not member.isfile():
                        raise ValueError("Unexpected non-regular member")
                    yield prefix + member.name.removeprefix("./"), archive.extractfile(member).read()
    else:
        raise ValueError("Expected a Vane source ZIP or Debian package")


def inventory(paths, commit=None):
    if commit and not re.fullmatch("[a-f0-9]{40}", commit):
        raise ValueError("Supply the full local release commit")
    components, refs, deps = [], set(), []
    releases = set()
    for path in sorted(paths, key=lambda p: p.name):
        if path.is_symlink() or not path.is_file() or path.stat().st_size > LIMIT:
            raise ValueError("Expected a regular release artifact")
        artifact = path.read_bytes()
        ref = "artifact:" + path.name
        contents = []
        for name, data in members(path, artifact):
            entry = PurePosixPath(name)
            if (entry.is_absolute() or not entry.name or "\\" in name
                    or {"..", ".git", ".local", "what_i_did.md", "__pycache__"} & set(entry.parts)):
                raise ValueError("Unexpected archive member")
            if entry.name == "__init__.py" and entry.parent.name == "vane":
                match = re.search(rb'^__version__ = "([0-9.]+)"', data, re.M)
                if match:
                    releases.add(match[1].decode())
            if name == "DEBIAN/control":
                match = re.search(rb"^Version: ([0-9]+\.[0-9]+\.[0-9]+)", data, re.M)
                if match:
                    releases.add(match[1].decode())
            contents.append({"type": "file", "name": str(entry), "hashes": hashes(data),
                             "bom-ref": ref + "#" + str(entry)})
        if not contents:
            raise ValueError("Empty archive")
        components.append({"type": "file", "name": path.name, "bom-ref": ref, "hashes": hashes(artifact),
                           "components": sorted(contents, key=lambda c: c["name"])})
        deps.append(ref)
    if len(releases) != 1:
        raise ValueError("Expected a single identifiable Vane release")
    dependencies = sorted(packages(all("helper" in p.name and p.suffix == ".deb" for p in paths)),
                          key=lambda c: c["name"])
    for component in components + dependencies:
        for item in [component, *component.get("components", [])]:
            if item["bom-ref"] in refs:
                raise ValueError("Duplicate component")
            refs.add(item["bom-ref"])
    info = [prop("distribution", "Vane v5.0.0 public release"),
            prop("coverage", "Packaged files and external Linux interfaces. Excludes transitive dependencies.")]
    if commit:
        info.append(prop("source-commit", commit))
    return {"bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
            "metadata": {"component": {"type": "application", "name": "Vane", "version": releases.pop(),
                                       "bom-ref": "vane", "properties": info,
                                       "licenses": [{"license": {"id": "GPL-3.0-only"}}]}},
            "components": components + dependencies,
            "dependencies": [{"ref": "vane", "dependsOn": deps + [c["bom-ref"] for c in dependencies]}]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit")
    parser.add_argument("artifacts", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps(inventory(args.artifacts, args.commit), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
