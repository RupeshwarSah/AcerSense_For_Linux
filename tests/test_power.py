import unittest
from unittest.mock import Mock
from gi.repository import Gio, GLib
from helper import control
from vane.backends import power


def bus(*responses):
    result = Mock()
    result.call_sync.side_effect = [Mock(unpack=lambda v=v: (v,)) for v in responses]
    return result


PROPS = {"ActiveProfile": "balanced", "Profiles": [{"Profile": k} for k in power.LABELS]}


class Power(unittest.TestCase):
    def test_shared_owner(self):
        self.assertEqual(control.PPD, power.PPD)
        self.assertEqual(control.UNITS, power.UNITS)
        service = bus(power.PPD, ":1.4", ":1.4", 0, PROPS)
        state = power.discover(service)
        self.assertTrue(all(c.args[6] == Gio.DBusCallFlags.NO_AUTO_START
                            for c in service.call_sync.call_args_list))
        self.assertEqual(power.select(state, False, {}, "")[2], "service")
        self.assertEqual(power.select(state, True, {}, "")[2], "platform")

    def test_conflict_hold_and_untrusted(self):
        for responses in [(power.PPD, ":1.4", ":1.5"),
                          (power.PPD, ":1.4", ":1.4", 1000),
                          (power.PPD, ":1.4", ":1.4", 0, PROPS | {"ActiveProfileHolds": [{}]}),
                          (["org.freedesktop.systemd1"], [("tlp.service",)])]:
            self.assertTrue(power.discover(bus(*responses)).problem)
            desktop = control.Desktop.__new__(control.Desktop)
            desktop.bus, desktop.gio, desktop.glib = bus(*responses), Gio, GLib
            with self.assertRaises(control.Denied):
                desktop.manager({"op": "service_profile", "mode": "Quiet"})
            self.assertFalse(any(c.args[3] == "Set" for c in desktop.bus.call_sync.call_args_list))

    def test_no_fallback_on_owner_change(self):
        d = control.Desktop.__new__(control.Desktop)
        d.bus = bus([power.PPD[0]], ":1.5", 0, PROPS, ":1.6")
        d.gio, d.glib, d.active = Gio, GLib, lambda: True
        with self.assertRaises(control.Denied):
            d.manager({"op": "service_profile", "mode": "Quiet"})
