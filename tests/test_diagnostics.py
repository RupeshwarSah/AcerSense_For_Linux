import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from vane import diagnostics, hardware
from vane.monitor import Snapshot, History


class PrivateReport(unittest.TestCase):
    def test_preview_cannot_reflect_external_strings(self):
        with TemporaryDirectory() as tmp:
            state = hardware.inspect_system(Path(tmp))
        secret = "alice /home/alice/secret 00:11:22:33:44:55"
        state.report.vendor = state.report.revision = state.report.kernel = secret
        state.report.add(secret, secret)
        state.report.issues.append(secret)
        text = diagnostics.preview(state, Snapshot(cpu_model=secret), [secret])
        self.assertNotIn("alice", text)
        self.assertNotIn("00:11", text)
        self.assertIsNone(json.loads(text)["kernel_series"])

    def test_private_exclusive_export(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "report"
            link = Path(tmp) / "link"
            link.symlink_to(path)
            with self.assertRaises(FileExistsError):
                diagnostics.export(link, "abc")
            self.assertFalse(path.exists())
            diagnostics.export(path, "preview")
            with self.assertRaises(FileExistsError):
                diagnostics.export(path, "new")
            self.assertEqual(path.read_text(), "preview")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_extended_series_drop_stale_samples(self):
        h = History()
        h.append(Snapshot(at=1, metrics={"gpu2_power": 3.1, "memory_usage": 25, "unrelated": 7},
                          fan_rpm=(0, 2000, 3000)))
        h.append(Snapshot(at=3))
        self.assertEqual(h.series("gpu2_power", 60), ((2, 3.1), (0, None)))
        self.assertEqual(h.series("fan3_rpm", 60)[0], (2, 3000))
        self.assertEqual(h.series("unrelated", 60)[0], (2, None))
        self.assertEqual(h.series("memory_usage", 60)[0], (2, 25))
