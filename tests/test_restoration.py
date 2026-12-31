"""Conditional firmware return on simulated devices."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from helper import control

if __package__:
    from . import acer_fixture
else:
    import acer_fixture


class Restoration(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        acer_fixture.attach(self.root)
        self.fan = self.root / acer_fixture.DEVICE / "predator_sense/fan_speed"
        self.fan.write_text("41,52")
        ac = self.root / "class/power_supply/AC"
        ac.mkdir(parents=True)
        (ac / "type").write_text("Mains")
        (ac / "online").write_text("1")
        self.req = dict(op="restore", cpu=41, gpu=52, ac=True)

    def test_only_matching_target_can_be_restored(self):
        for extra in ({"ac": 1}, {"ac": False}, {"cpu": 42}, {"gpu": 51}, {"gpu": False},
                      {"path": "/sys"}, {"cpu": 0, "gpu": 0}):
            write = Mock()
            with self.assertRaises(control.Denied):
                control.apply(self.req | extra, self.root, write)
            write.assert_not_called()
        status = control.apply(self.req, self.root, lambda p, v: p.write_text(v))
        self.assertEqual(status, "confirmed")
        self.assertEqual(self.fan.read_text(), "0,0")

    def test_session_requires_matching_last_action(self):
        desktop = control.Desktop.__new__(control.Desktop)
        desktop.last_target = (50, 50)
        with self.assertRaises(control.Denied):
            desktop.dispatch(self.req)
