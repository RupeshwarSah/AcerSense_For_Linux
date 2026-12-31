"""Unprivileged protocol and policy checks. No pkexec or real sysfs writes."""

import json
import os
from pathlib import Path
import select
import stat
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from xml.etree import ElementTree

if __package__:
    from . import acer_fixture as acer
else:
    import acer_fixture as acer

from helper import control as ctl

PROJECT = Path(__file__).resolve().parents[1]
FAN = {"op": "fan", "cpu": 47, "gpu": 76, "confirmed": False}
ZONES = {"op": "zones", "colors": ["0ab012", "ffe414", "000001", "123abc"], "brightness": 83}
EFFECT = {"op": "effect", "values": [4, 3, 90, 1, 45, 66, 255]}
PROFILE = {"op": "profile", "mode": "Performance"}
BATTERY = {"op": "battery", "enabled": True}
TIMEOUT = {"op": "timeout", "enabled": False}
VALID = (FAN, ZONES, EFFECT, PROFILE, BATTERY, TIMEOUT)
FRAME = json.dumps(FAN).encode("ascii") + b"\n"


class ValidationTest(unittest.TestCase):
    def test_json_structure_encoding_and_limits(self):
        for bad in (b"", b'{"op":"fan","op":"battery"}', b"null", b"[]", b"false", b"{}",
                    b'{"op":12}', b'{"op":null}', b'{"op":"fan"}{}', b"\xff", b"{",
                    b" " * ctl.MAX_FRAME + FRAME, b'{"op":"fan","nested":{"a":0,"a":1}}'):
            with self.subTest(bad=bad), self.assertRaises(ctl.Denied):
                ctl.decode(bad)
        self.assertEqual(ctl.decode(FRAME[:-1]), FAN)

    def test_closed_operation_set_and_exact_keys(self):
        for op in ("file", "shell", "calibrate", "sudo", "write", "environment", "turbo"):
            with self.assertRaises(ctl.Denied):
                ctl.validate({"op": op})
        for req in VALID:
            for key in req:
                with self.assertRaises(ctl.Denied):
                    ctl.validate({k: v for k, v in req.items() if k != key})
            for arg in ({"path": "/tmp/untrusted"}, {"argv": ["command"]},
                        {"env": {"PATH": "/tmp"}}, {"root": "../"}, {"command": "true"}):
                with self.assertRaises(ctl.Denied):
                    ctl.validate(req | arg)

    def test_invalid_types_ranges_and_shell_text(self):
        for value in (-1, 101, 3.0, True, False, None, "60", "42; command", "42\n0", [], {}):
            for key in ("cpu", "gpu"):
                with self.assertRaises(ctl.Denied):
                    ctl.validate(FAN | {key: value})
        for mode in ("Turbo", "performance", "Balanced\n", "Quiet; command", "../", [], True):
            with self.assertRaises(ctl.Denied):
                ctl.validate(PROFILE | {"mode": mode})
        for value in (0, 1, "0", "1", 0.0, None, [], {}):
            for req in (BATTERY, TIMEOUT):
                with self.assertRaises(ctl.Denied):
                    ctl.validate(req | {"enabled": value})
            with self.assertRaises(ctl.Denied):
                ctl.validate(FAN | {"confirmed": value})

    def test_low_speed_confirmation_is_per_request_and_per_channel(self):
        for key in ("cpu", "gpu"):
            for value in (1, 25, 39):
                low = FAN | {key: value}
                with self.assertRaises(ctl.Denied):
                    ctl.validate(low)
                ctl.validate(low | {"confirmed": True})
                with self.assertRaises(ctl.Denied):
                    ctl.validate(low)
            for value in (0, 40, 100):
                ctl.validate(FAN | {key: value})

    def test_rgb_schema_and_effect_rules(self):
        for color in ("AABBCC", "#aabbcc", "000000\n", "gggggg", "12345", "00,000",
                      "aa;cmd", "a" * 7, "0" * 100, 123456, None, []):
            with self.assertRaises(ctl.Denied):
                ctl.validate(ZONES | {"colors": [color] * 4})
        for malformed in ({"colors": ["123456"] * 3}, {"colors": ["123456"] * 5},
                          {"brightness": 101}, {"brightness": -1}, {"brightness": True}):
            with self.assertRaises(ctl.Denied):
                ctl.validate(ZONES | malformed)
        for values in (None, [], [0] * 7, [1] * 8, [1, 2, 30, 0, 1, 1, 1],
                       [2, 9, 100, 0, 10, 0, 0], [3, 9, 100, 0, 0, 0, 0],
                       [4, 9, 100, 0, 0, 0, 0], [5, 9, 100, 1, 0, 0, 0]):
            with self.assertRaises(ctl.Denied):
                ctl.validate(EFFECT | {"values": values})
        for i, limit in enumerate((7, 9, 100, 2, 255, 255, 255)):
            for value in (-1, limit + 1, True, "1"):
                values = EFFECT["values"].copy()
                values[i] = value
                with self.assertRaises(ctl.Denied):
                    ctl.validate(EFFECT | {"values": values})


@unittest.skipIf(os.geteuid() == 0, "use a normal user for fake device testing")
class FakeDeviceTest(unittest.TestCase):
    def setUp(self):
        local = PROJECT / ".local"
        local.mkdir(exist_ok=True)
        self.assertFalse(local.is_symlink())
        tmp = TemporaryDirectory(dir=local)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        acer.attach(self.root)
        self.put("class/power_supply/AC/type", "Mains")
        self.ac = self.put("class/power_supply/AC/online", "1")
        self.profile = self.put("firmware/acpi/platform_profile", "balanced")
        self.choices = self.put("firmware/acpi/platform_profile_choices",
                                "low-power quiet balanced balanced-performance performance")
        self.module = self.root / acer.MODULE / "initstate"
        self.fan = self.put(ctl.DEVICE / "predator_sense/fan_speed", "0,0")
        self.battery = self.put(ctl.DEVICE / "predator_sense/battery_limiter", "0")
        self.timeout = self.put(ctl.DEVICE / "predator_sense/backlight_timeout", "1")
        self.effect = self.put(ctl.DEVICE / "four_zoned_kb/four_zone_mode", "0,0,0,0,0,0,0")
        self.zones = self.put(ctl.DEVICE / "four_zoned_kb/per_zone_mode", "000000," * 4 + "0")
        self.write = Mock(side_effect=self.fake_write)

    def put(self, rel, value):
        path = self.root / rel
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(value)
        return path

    def fake_write(self, path, value):
        self.assertTrue(path.resolve(strict=True).is_relative_to(self.root))
        path.write_text(value + "\n")

    def apply(self, req):
        return ctl.apply(req, self.root, self.write)

    def test_canonical_fan_order_on_predator_and_nitro(self):
        for a, b in ((0, 0), (100, 100), (47, 76), (0, 55), (78, 0)):
            self.assertEqual(self.apply(FAN | {"cpu": a, "gpu": b}), "confirmed")
            self.write.assert_called_with(self.fan, f"{a},{b}")
        acer.set_family(self.root, nitro=True)
        nitro = self.root / ctl.DEVICE / "nitro_sense/fan_speed"
        self.assertEqual(self.apply(FAN), "confirmed")
        self.write.assert_called_with(nitro, "47,76")

    def test_nitro_mapping_and_no_predator_keyboard_access(self):
        acer.set_family(self.root, nitro=True)
        nitro = self.root / ctl.DEVICE / "nitro_sense"
        for req, path, value in ((BATTERY, nitro / "battery_limiter", "1"),
                                 (TIMEOUT, nitro / "backlight_timeout", "0"),
                                 (PROFILE, self.profile, "balanced-performance")):
            self.assertEqual(self.apply(req), "confirmed")
            self.write.assert_called_with(path, value)
        self.write.reset_mock()
        self.assert_rejected((ZONES, EFFECT))
        self.put("class/dmi/id/product_name", "Nitro AN515-54")
        self.assert_rejected()

    def test_profile_names_ac_and_failed_capabilities(self):
        for mode, expected in (("Quiet", "quiet"), ("Balanced", "balanced"),
                               ("Performance", "balanced-performance")):
            self.assertEqual(self.apply(PROFILE | {"mode": mode}), "confirmed")
            self.write.assert_called_with(self.profile, expected)
        self.ac.write_text("0")
        self.apply(PROFILE | {"mode": "Balanced"})
        self.write.reset_mock()
        for mode in ("Quiet", "Performance"):
            with self.assertRaises(ctl.Denied):
                self.apply(PROFILE | {"mode": mode})
        self.ac.write_text("1")
        self.choices.write_text("quiet balanced performance")
        with self.assertRaises(ctl.Denied):
            self.apply(PROFILE)
        self.write.assert_not_called()

    def test_generic_non_acer_mapping(self):
        acer.detach(self.root)
        self.put("class/dmi/id/sys_vendor", "Other")
        self.put("class/dmi/id/product_name", "Test")
        self.choices.write_text("low-power balanced performance")
        self.apply(PROFILE)
        self.write.assert_called_with(self.profile, "performance")
        self.apply(PROFILE | {"mode": "Quiet"})
        self.write.assert_called_with(self.profile, "low-power")

    def test_boolean_controls_both_directions(self):
        for req, file in ((BATTERY, self.battery), (TIMEOUT, self.timeout)):
            for flag in (True, False):
                self.assertEqual(self.apply(req | {"enabled": flag}), "confirmed")
                self.write.assert_called_with(file, str(int(flag)))

    def test_rgb_readback_and_no_readback(self):
        for req, file, expected in ((ZONES, self.zones, "0ab012,ffe414,000001,123abc,83"),
                                    (EFFECT, self.effect, "4,3,90,1,45,66,255")):
            self.write.side_effect = self.fake_write
            self.assertEqual(self.apply(req), "confirmed")
            self.write.assert_called_with(file, expected)
            self.write.side_effect = lambda path, _: path.write_text("")
            self.assertEqual(self.apply(req), "submitted")

    def test_zone_write_must_exit_dynamic_effect(self):
        self.effect.write_text("3,4,100,1,0,0,0")
        with self.assertRaisesRegex(ctl.Denied, "dynamic effect"):
            self.apply(ZONES)

    def test_readback_mismatch_and_write_error(self):
        self.write.side_effect = None
        for req in VALID:
            with self.subTest(req=req), self.assertRaisesRegex(ctl.Denied, "confirm"):
                self.apply(req)
        self.write.side_effect = PermissionError("fixture")
        with self.assertRaises(PermissionError):
            self.apply(FAN)

    def assert_rejected(self, requests=VALID):
        for req in requests:
            with self.subTest(operation=req["op"]), self.assertRaises(ctl.Denied):
                self.apply(req)
        self.write.assert_not_called()

    def test_unverified_dmi_cannot_use_present_controls(self):
        for model in ("Unknown", "Predator PHN16-710", "Predator PH315-52",
                      "Predator PH315-53", "Nitro AN16-41"):
            with self.subTest(model=model):
                self.put("class/dmi/id/product_name", model)
                self.assert_rejected()
        self.put("class/dmi/id/product_name", "Predator PHN16-71")
        self.put("class/dmi/id/sys_vendor", "Other")
        self.assert_rejected()

    def test_ambiguous_or_incorrect_group_blocks_all_controls(self):
        conflict = self.root / ctl.DEVICE / "nitro_sense"
        conflict.symlink_to(self.root / "absent")
        self.assert_rejected()
        conflict.unlink()
        self.put(ctl.DEVICE / "nitro_sense/fan_speed", "0,0")
        self.assert_rejected()
        self.fan.parent.rename(self.root / "hidden")
        self.assert_rejected()

    def test_wrong_module_or_unknown_revision_blocks_all_controls(self):
        version = self.module.with_name("srcversion")
        original = version.read_text()
        version.write_text("UNKNOWN")
        self.assert_rejected()
        version.unlink()
        self.assert_rejected()
        version.write_text(original)
        link = self.root / ctl.DEVICE / "driver/module"
        link.unlink()
        link.symlink_to(self.put("module/acer_wmi/initstate", "live").parent)
        self.assert_rejected()

    def test_forced_or_missing_parameters_block_all_controls(self):
        for name, expected in acer.PARAMETERS.items():
            with self.subTest(parameter=name):
                path = self.module.parent / "parameters" / name
                path.write_text("Y" if expected == "N" else "1")
                self.assert_rejected()
                path.unlink()
                self.assert_rejected()
                path.write_text(expected)

    def test_profile_requires_one_identified_acer_provider(self):
        provider = self.root / acer.PROVIDER
        second = self.put(acer.PROVIDER.parent / "platform-profile-1/name", "another")
        self.assert_rejected((PROFILE,))
        second.parent.rename(self.root / "removed")
        (provider / "name").write_text("another")
        self.assert_rejected((PROFILE,))
        (provider / "name").write_text("acer-wmi")
        (provider / "device").unlink()
        (provider / "device").symlink_to(self.root / "devices/platform")
        self.assert_rejected((PROFILE,))
        provider.rename(self.root / "missing")
        self.assert_rejected((PROFILE,))

    def test_driver_disappears_or_returns_invalid_state(self):
        self.module.write_text("going")
        self.assert_rejected()
        self.module.write_text("live")
        self.fan.write_text("0,101")
        self.timeout.write_text("error")
        self.battery.write_text("-1")
        for req in (FAN, TIMEOUT, BATTERY):
            with self.assertRaises(ctl.Denied):
                self.apply(req)
        self.fan.unlink()
        with self.assertRaises(ctl.Denied):
            self.apply(FAN)
        self.write.assert_not_called()

    def test_symlink_and_untrusted_target_rejected(self):
        target = self.put("unexpected-target", "0,0")
        self.fan.unlink()
        self.fan.symlink_to(target)
        with self.assertRaises(ctl.Denied):
            self.apply(FAN)
        self.write.assert_not_called()
        with self.assertRaises(ctl.Denied):
            ctl.safe_write(target, "5,5")
        with patch.object(ctl, "SYS", self.root):
            for path in (target, self.fan):
                with self.assertRaises(ctl.Denied):
                    ctl.safe_write(path, "5,5")
        self.assertEqual(target.read_text(), "0,0")
        self.assertFalse(ctl.trusted_install(self.fan))
        self.assertFalse(ctl.trusted_install(target))

    def test_safe_write_checks_permissions_and_length(self):
        with patch.object(ctl, "SYS", self.root), patch("os.fstat") as fstat, \
             patch("os.write", return_value=1) as write:
            fstat.return_value = SimpleNamespace(st_mode=stat.S_IFREG | 0o666, st_uid=0)
            with self.assertRaises(ctl.Denied):
                ctl.safe_write(self.fan, "47,76")
            write.assert_not_called()
            fstat.return_value = SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_uid=0)
            with self.assertRaisesRegex(ctl.Denied, "Incomplete"):
                ctl.safe_write(self.fan, "47,76")
            self.assertEqual(write.call_args.args[1], b"47,76\n")
        self.assertEqual(self.fan.read_text(), "0,0")


class PipeTest(unittest.TestCase):
    """Real anonymous pipes, with a simulated parent fd and hardware executor."""

    def setUp(self):
        self.reader, self.request = os.pipe()
        self.response, self.writer = os.pipe()
        self.pid, self.signal = os.pipe()
        self.fds = {self.reader, self.request, self.response, self.writer, self.pid, self.signal}
        self.execute = Mock(return_value="confirmed")
        self.active = True
        self.errors = []
        self.worker = Thread(target=self.serve, daemon=True)
        self.addCleanup(self.shutdown)
        self.worker.start()
        self.assertEqual(self.reply(), {"ready": 1})

    def serve(self):
        try:
            ctl.serve(self.reader, self.writer, self.pid, lambda: self.active, self.execute)
        except Exception as exc:
            self.errors.append(exc)

    def reply(self):
        self.assertTrue(select.select([self.response], [], [], 2)[0], "missing helper reply")
        return json.loads(os.read(self.response, ctl.MAX_FRAME))

    def close(self, fd):
        if fd in self.fds:
            self.fds.remove(fd)
            os.close(fd)

    def shutdown(self):
        self.close(self.signal)
        self.worker.join(3)
        for fd in list(self.fds):
            self.close(fd)
        self.assertFalse(self.worker.is_alive())
        self.assertEqual(self.errors, [])

    def stopped(self):
        self.worker.join(3)
        self.assertFalse(self.worker.is_alive())
        self.execute.assert_not_called()

    def test_multiple_requests_and_error_isolation(self):
        os.write(self.request, b"not-json\n")
        self.assertIn("error", self.reply())
        self.execute.assert_not_called()
        self.execute.side_effect = [ctl.Denied("Unsupported"), OSError("private path"), "confirmed"]
        for key in ("error", "error", "status"):
            os.write(self.request, FRAME[:8])
            os.write(self.request, FRAME[8:])
            reply = self.reply()
            self.assertIn(key, reply)
            self.assertNotIn("private path", str(reply))
        self.assertEqual(self.execute.call_count, 3)
        self.execute.assert_called_with(FAN)

    def test_oversized_message_closes_connection(self):
        os.write(self.request, b" " * (ctl.MAX_FRAME + 1))
        self.assertIn("error", self.reply())
        self.stopped()

    def test_batched_frames_are_rejected(self):
        os.write(self.request, FRAME * 2)
        self.assertIn("error", self.reply())
        self.stopped()

    def test_lock_before_operation(self):
        self.active = False
        os.write(self.request, FRAME)
        self.stopped()

    def test_gui_exits(self):
        os.write(self.signal, b"1")
        self.stopped()

    def test_disconnect_mid_frame(self):
        os.write(self.request, FRAME[:-1])
        self.close(self.request)
        self.stopped()

    def test_reader_disappears(self):
        self.close(self.response)
        self.stopped()


class PolicyTest(unittest.TestCase):
    def test_policy_has_one_non_cached_action_for_installed_path(self):
        xml = ElementTree.parse(PROJECT / "helper/dev.vane.Vane.policy")
        action, = xml.findall("action")
        self.assertEqual(action.attrib["id"], "dev.vane.Vane.control")
        self.assertEqual(action.findtext("defaults/allow_any"), "no")
        self.assertEqual(action.findtext("defaults/allow_inactive"), "no")
        self.assertEqual(action.findtext("defaults/allow_active"), "auth_admin")
        self.assertEqual(action.findtext("annotate[@key='org.freedesktop.policykit.exec.path']"),
                         str(ctl.EXEC))
        self.assertTrue(ctl.EXEC.is_absolute())
        self.assertFalse(ctl.EXEC.is_relative_to(PROJECT))

    def test_reject_insecure_executable_or_ancestor(self):
        for mode, uid in ((stat.S_IFREG | 0o775, 0), (stat.S_IFREG | 0o755, 1000),
                          (stat.S_IFLNK | 0o755, 0)):
            with patch.object(Path, "lstat", return_value=SimpleNamespace(st_mode=mode, st_uid=uid)):
                self.assertFalse(ctl.trusted_install(ctl.EXEC))
        with patch.object(Path, "lstat", side_effect=[
                SimpleNamespace(st_mode=stat.S_IFREG | 0o755, st_uid=0),
                SimpleNamespace(st_mode=stat.S_IFDIR | 0o777, st_uid=0)]):
            self.assertFalse(ctl.trusted_install(ctl.EXEC))

    def test_unauthorized_helper_start_never_serves(self):
        with patch.object(ctl, "serve") as serve:
            with patch("os.getuid", return_value=1000), self.assertRaises(ctl.Denied):
                ctl.main()
            with patch("os.getuid", return_value=0), patch("os.geteuid", return_value=0), \
                 patch("sys.flags", SimpleNamespace(isolated=1, no_site=1)), \
                 patch.object(ctl, "trusted_install", return_value=True), \
                 patch.dict(os.environ, {"PKEXEC_UID": "0"}, clear=True):
                for args in ([str(ctl.EXEC), "extra"], ["./control.py"], [str(ctl.EXEC)]):
                    with patch("sys.argv", args), self.assertRaises(ctl.Denied):
                        ctl.main()
            serve.assert_not_called()

    def test_logind_session_restrictions(self):
        session = ctl.Desktop.__new__(ctl.Desktop)
        session.uid = 1000
        session.path = "/session"
        good = dict(User=(1000, "/user"), Type="wayland", Class="user", Active=True,
                    State="active", Seat=("seat0", "/seat"), LockedHint=False,
                    IdleHint=False, Remote=False)
        session.properties = Mock(return_value=good)
        self.assertTrue(session.active())
        for key, value in dict(User=(1001, "/other"), Type="tty", Class="greeter", Active=False,
                               State="closing", Seat=("", "/"), LockedHint=True, IdleHint=True,
                               Remote=True).items():
            session.properties.return_value = good | {key: value}
            with self.subTest(key=key):
                self.assertFalse(session.active())


class DesktopClientTest(unittest.TestCase):
    """Simulated launcher and PolicyKit replies, without authentication prompts."""

    def setUp(self):
        from vane import session
        self.client = session.Session(Mock())
        self.child = Mock()

    def test_missing_helper_never_prompts(self):
        with patch("vane.session.installed", return_value=False), \
             patch("vane.session.subprocess.Popen") as launch:
            self.client.start()
            self.assertFalse(self.client.unlocked)
            launch.assert_not_called()

    def test_cancelled_authentication_and_stale_replies(self):
        self.client.child = self.child
        self.client.disconnected(self.child, 126)
        self.client.receive(self.child, {"ready": 1})
        self.assertFalse(self.client.unlocked)
        self.assertIsNone(self.client.child)
        self.assertIn("cancel", self.client.changed.call_args.args[0].lower())
        self.child.stdin.close.assert_called_once()

    def test_lock_and_pending_request(self):
        self.client.child = self.child
        done = Mock()
        self.client.request(FAN, done)
        self.child.stdin.write.assert_not_called()
        self.client.receive(self.child, {"ready": 1})
        self.assertTrue(self.client.unlocked)
        self.client.request(FAN | {"data": "x" * 512}, done)
        self.child.stdin.write.assert_not_called()
        with patch("vane.session.GLib.timeout_add_seconds", return_value=0):
            self.client.request(FAN, done)
            self.client.request(FAN, done)
        self.child.stdin.write.assert_called_once()
        self.assertEqual(json.loads(self.child.stdin.write.call_args.args[0]), FAN)
        done.reset_mock()
        self.client.close()
        done.assert_called_once()
        self.assertTrue(done.call_args.args[1])
        self.assertFalse(self.client.unlocked)
        self.child.stdin.close.assert_called_once()

    def test_helper_dies_during_request(self):
        self.client.child = self.child
        self.client.receive(self.child, {"ready": 1})
        self.child.stdin.write.side_effect = BrokenPipeError
        done = Mock()
        self.client.request(FAN, done)
        self.assertFalse(self.client.unlocked)
        done.assert_called_once()
        self.assertTrue(done.call_args.args[1])
