"""Exercise the release builder and extract into a temporary unprivileged tree."""
from pathlib import Path
import io
import os
import runpy
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
BUILDER = runpy.run_path(str(ROOT / "packaging/build.py"))
BUILD = BUILDER["build"]
DPKG = BUILDER["DPKG"]


def contents(package, kind):
    payload = subprocess.check_output([DPKG, kind, package])
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as archive:
        result = {}
        for entry in archive:
            path = Path(entry.name)
            if (path.is_absolute() or ".." in path.parts or not (entry.isdir() or entry.isfile())
                    or entry.uid != 0 or entry.gid != 0 or entry.mode & 0o7022):
                raise ValueError(f"Invalid archive member {path}")
            if entry.isfile():
                if path in result:
                    raise ValueError(f"Duplicate payload {path}")
                result[path] = entry.mode
        return result


class Package(unittest.TestCase):
    def test_no_root_build(self):
        with patch("os.geteuid", return_value=0), self.assertRaises(SystemExit):
            BUILD(Path("unused"))

    def test_tampered_policy(self):
        reader = BUILDER["read"]

        def altered(name):
            return reader(name) + (b"changed" if name.endswith(".policy") else b"")

        with patch.dict(BUILD.__globals__, read=altered), self.assertRaisesRegex(ValueError, "Unreviewed"):
            BUILDER["inputs"]()

    def test_runtime_allowlist_and_copyright(self):
        ui = BUILDER["inputs"]()["vane"]
        expected = {prefix + p for prefix, group in (("vane/", "APP"), ("vane/backends/", "BACKENDS"))
                    for p in BUILDER[group]}
        source = {p.relative_to(ROOT).as_posix() for p in (ROOT / "vane").rglob("*")
                  if p.suffix in (".py", ".css", ".svg") and "__pycache__" not in p.parts}
        self.assertEqual(expected, source, "Review changes to packaged runtime files")
        for relative in expected:
            contents, mode = ui["usr/share/vane/" + relative]
            self.assertEqual(mode, 0o644)
            self.assertEqual(contents, (ROOT / relative).read_bytes())
        for name, files in BUILDER["inputs"]().items():
            notice, mode = files[f"usr/share/doc/{name}/copyright"]
            self.assertEqual(mode, 0o644)
            self.assertIn((ROOT / "docs/Attribution.md").read_bytes(), notice)
            self.assertIn((ROOT / "LICENSE").read_bytes(), notice)

    @unittest.skipUnless(os.access(DPKG, os.X_OK) and os.geteuid(), "Non-root dpkg-deb required")
    def test_payload_verifier_rejects_unexpected_entries_and_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = BUILD(Path(tmp))["vane-helper"]
            files = BUILDER["inputs"]()["vane-helper"]
            control = subprocess.check_output([DPKG, "--ctrl-tarfile", package])
            with tarfile.open(fileobj=io.BytesIO(control), mode="r:") as archive:
                metadata = archive.extractfile("./control").read()
            verify = BUILDER["verify"]
            env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
            with self.assertRaises(ValueError):
                verify(package, files, metadata + b"altered", env)
            with self.assertRaises(ValueError):
                verify(package, {}, metadata, env)
            with self.assertRaises(ValueError):
                verify(package, files | {"usr/bin/extra": (b"extra", 0o755)}, metadata, env)
            with self.assertRaises(ValueError):
                exe = "usr/libexec/vane-helper"
                verify(package, files | {exe: (files[exe][0], 0o777)}, metadata, env)

    @unittest.skipIf(os.geteuid() == 0, "Non-root build only")
    def test_refuse_output_links_and_build_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / f'vane_{BUILDER["RELEASE"]}_all.deb'
            target.symlink_to(root / "unexpected")
            with self.assertRaisesRegex(ValueError, "link"):
                BUILD(root)
            self.assertFalse((root / "unexpected").exists())
            target.unlink()
            target.write_bytes(b"previous package")
            with patch("subprocess.run", side_effect=OSError), self.assertRaises(OSError):
                BUILD(root)
            self.assertEqual(target.read_bytes(), b"previous package")
            self.assertEqual(list(root.iterdir()), [target])

    def test_interrupted_manual_removal_remains_verifiable(self):
        # Simulate refusal of the second authorization without invoking an installer.
        tool = runpy.run_path(str(ROOT / "setup-helper.py"))
        exe, policy = (p[1] for p in reversed(tool["FILES"]))
        owned = {exe, policy}

        def remove(args):
            self.assertEqual(args[0], "/usr/bin/unlink")
            if Path(args[-1]) == policy:
                raise subprocess.CalledProcessError(126, args)
            owned.remove(Path(args[-1]))

        with patch.dict(tool["main"].__globals__,
                        trusted=lambda path, mode: path in owned, elevate=remove, print=lambda *a: None), \
                patch("os.geteuid", return_value=1000), patch("os.path.lexists", side_effect=owned.__contains__):
            with self.assertRaises(subprocess.CalledProcessError):
                tool["main"]("remove")
            self.assertEqual(owned, {policy})

    @unittest.skipUnless(os.access(DPKG, os.X_OK) and os.geteuid(), "Non-root dpkg-deb required")
    def test_reproducible_split_and_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            packages = BUILD(root / "first")
            other = BUILD(root / "second")
            manifests = {}
            prefix = root / "extraction"
            for name, package in packages.items():
                self.assertEqual(package.read_bytes(), other[name].read_bytes())
                for field, value in (("Package", name), ("Architecture", "all"),
                                     ("Maintainer", BUILDER["MAINTAINER"]),
                                     ("Homepage", BUILDER["HOMEPAGE"]), ("Version", BUILDER["RELEASE"])):
                    actual = subprocess.check_output([DPKG, "--field", package, field], text=True)
                    self.assertEqual(actual.strip(), value)
                self.assertEqual(contents(package, "--ctrl-tarfile"), {Path("control"): 0o644})
                manifests[name] = contents(package, "--fsys-tarfile")
                subprocess.run([DPKG, "--extract", package, prefix], check=True)
            ui, helper = manifests["vane"], manifests["vane-helper"]
            policy = Path("usr/share/polkit-1/actions/dev.vane.Vane.policy")
            exe = Path("usr/libexec/vane-helper")
            self.assertEqual(helper, {policy: 0o644, exe: 0o755,
                                      Path("usr/share/doc/vane-helper/copyright"): 0o644})
            self.assertFalse(ui.keys() & helper.keys())
            self.assertEqual(ui[Path("usr/bin/vane")], 0o755)
            self.assertEqual(ui[Path("usr/share/vane/setup-helper.py")], 0o755)
            self.assertIn(Path("usr/share/vane/vane/__main__.py"), ui)
            self.assertIn(Path("usr/share/applications/dev.vane.Vane.desktop"), ui)
            self.assertIn(Path("usr/share/icons/hicolor/scalable/apps/dev.vane.Vane.svg"), ui)
            self.assertFalse(any(p.name == "what_i_did.md" or "__pycache__" in p.parts for p in ui))
            for p, ref in ((exe, "control.py"), (policy, policy.name)):
                self.assertEqual((prefix / p).read_bytes(),
                                 (prefix / "usr/share/vane/helper" / ref).read_bytes())
            # Model package-owned file removal inside the synthetic prefix only.
            unrelated = prefix / "usr/share/unrelated"
            unrelated.write_text("untouched")
            for files in (helper, ui):
                for path in files:
                    (prefix / path).unlink()
            self.assertEqual([p for p in prefix.rglob("*") if p.is_file()], [unrelated])
            self.assertEqual(unrelated.read_text(), "untouched")
