"""Regression checks for public ZIP inputs and safe extraction."""
import io
import stat
import unittest
import warnings
from zipfile import ZipFile, ZipInfo

from tools import release


class PublicZip(unittest.TestCase):
    def verify(self, extras=(), launcher=0o100755, readme=b"text"):
        stream = io.BytesIO()
        with ZipFile(stream, "w") as archive, warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            for name, bits, data in [
                    ("", stat.S_IFDIR | 0o755, b""),
                    ("README.md", 0o100644, readme),
                    ("run.sh", launcher, b"script"), *extras]:
                entry = ZipInfo(release.PREFIX + name)
                entry.external_attr = bits << 16
                archive.writestr(entry, data)
        release.check(stream, {"README.md": b"text", "run.sh": b"script"})

    def test_accept_public_readme(self):
        self.assertTrue({"README.md", "LICENSE", "run.sh"} <= release.FILES)
        self.assertFalse({"what_i_did.md", ".env"} & release.FILES)
        self.verify()

    def test_reject_extra_private_or_unsafe_entries(self):
        for name in ("what_i_did.md", ".git/config", ".local/data", "README.md",
                     "../escape", "unrelated.zip", ".env", "__pycache__/cache.pyc"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.verify([(name, 0o100644, b"text")])

    def test_reject_changed_bytes(self):
        with self.assertRaises(ValueError):
            self.verify(readme=b"fake")

    def test_reject_link_or_unsafe_mode(self):
        for mode in (0o120755, 0o100644, 0o104755, 0o100777):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                self.verify(launcher=mode)
