import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from tools import sbom


class Inventory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "Vane.zip"
        with zipfile.ZipFile(self.source, "w") as archive:
            archive.writestr("Vane/vane/__init__.py", '__version__ = "5.0.0"')
            archive.writestr("Vane/vane/data", b"example")

    def test_reproducible_and_exact_file_hashes(self):
        data = sbom.inventory([self.source], "0" * 40)
        self.assertEqual(data, sbom.inventory([self.source], "0" * 40))
        self.assertNotIn(str(self.source.parent), json.dumps(data))
        package = data["components"][0]
        self.assertEqual(package["hashes"][0]["content"],
                         hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(package["components"][1]["hashes"][0]["content"],
                         hashlib.sha256(b"example").hexdigest())
        self.assertEqual(set(data["dependencies"][0]["dependsOn"]),
                         {c["bom-ref"] for c in data["components"]})
        versions = {c["name"]: c.get("version") for c in data["components"]}
        self.assertIn("python3-gi", versions)
        self.assertIsNone(versions["python3-gi"])
        app = data["metadata"]["component"]
        self.assertEqual(app["licenses"], [{"license": {"id": "GPL-3.0-only"}}])
        self.assertIn({"name": "vane:source-commit", "value": "0" * 40}, app["properties"])
        self.assertIn("libgtk-4-1", versions)
        self.assertNotIn("git", versions)

    def test_reject_duplicate_and_private_inputs(self):
        with self.assertRaises(ValueError):
            sbom.inventory([self.source, self.source])
        with zipfile.ZipFile(self.source, "a") as archive:
            archive.writestr("Vane/what_i_did.md", b"private")
        with self.assertRaises(ValueError):
            sbom.inventory([self.source])

    @unittest.skipUnless(Path("/usr/bin/dpkg-deb").is_file(), "Requires dpkg-deb")
    def test_synthetic_debian_package(self):
        import subprocess
        root = self.source.parent / "pkg"
        (root / "DEBIAN").mkdir(parents=True)
        (root / "DEBIAN/control").write_text(
            "Package: vane-helper\nVersion: 5.0.0-1\nArchitecture: all\n"
            "Maintainer: Local <local@invalid.example>\nDescription: test\n")
        (root / "file").write_text("fixture")
        deb = self.source.parent / "vane-helper.deb"
        subprocess.run(["/usr/bin/dpkg-deb", "--root-owner-group", "--build", root, deb],
                       check=True, stdout=subprocess.DEVNULL)
        bom = sbom.inventory([deb])
        self.assertEqual([f["name"] for f in bom["components"][0]["components"]],
                         ["DEBIAN/control", "file"])
        self.assertNotIn("libgtk-4-1", {c["name"] for c in bom["components"]})
        self.assertIn("polkitd", {c["name"] for c in bom["components"]})
