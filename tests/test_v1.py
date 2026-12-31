from pathlib import Path
import json
import os
import runpy
import tempfile
import unittest
from unittest.mock import patch

from vane import config, fans
from helper import control


class V1Test(unittest.TestCase):
    def test_config(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}):
            data = config.load()
            data.update(theme="Light", custom=[26, 53], interval=5, unit="°F", startup=False)
            config.save(dict(data, password="not-saved", secret="not-saved"))
            self.assertEqual(config.load(), data)
            self.assertEqual(config.path().stat().st_mode & 0o777, 0o600)
            config.path().write_text("not json")
            self.assertEqual(config.load(), config.clean({}))
            for bad in (dict(version=2, custom=[90, 91]), dict(version=1, theme=["Light"],
                        interval=True, custom=[True, 30], startup="yes", width=-1)):
                config.path().write_text(json.dumps(bad))
                self.assertEqual(config.load(), config.clean({}))

    def test_mode_and_draft(self):
        d = fans.Draft((52, 64))
        with self.assertRaises(ValueError):
            d.request()
        d.observe((0, 0))
        self.assertEqual(d.targets, (0, 0))
        d.choose("Custom")
        self.assertEqual(d.targets, (52, 64))
        d.adjust(1, 8)
        self.assertTrue(d.low)
        with self.assertRaises(ValueError):
            d.request()
        self.assertEqual(d.request(True), dict(op="fan", cpu=52, gpu=8, confirmed=True))
        d.choose("High")
        d.observe((100, 100))
        self.assertEqual(d.editing, "High")
        d.observe((0, 0))
        self.assertEqual(d.editing, "Automatic")
        d.choose("Custom")
        self.assertEqual(d.custom, (52, 8))
        d.observe((85, 0))
        self.assertEqual(d.editing, "Custom")

    def test_installer_pins_bytes_and_modes(self):
        setup = runpy.run_path(str(Path(__file__).resolve().parents[1] / "setup-helper.py"))
        for name, path, mode in setup["FILES"]:
            self.assertTrue(setup["source"](name))
            self.assertEqual(mode, 0o755 if name == "control.py" else 0o644)
            self.assertIn(str(path), ["/usr/libexec/vane-helper",
                                       "/usr/share/polkit-1/actions/dev.vane.Vane.policy"])
        with tempfile.TemporaryDirectory() as tmp:
            test = Path(tmp) / "test"
            test.symlink_to("/usr/bin/python3")
            with self.assertRaises(SystemExit):
                setup["trusted"](test, 0o755)

    def test_unsupported_limiter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = root / "module/linuwu_sense"
            module.mkdir(parents=True)
            (module / "initstate").write_text("live")
            dev = root / control.DEVICE
            (dev / "driver").mkdir(parents=True)
            (dev / "driver/module").symlink_to(module)
            (dev / "predator_sense").mkdir()
            (dev / "predator_sense/battery_limiter").write_text("0")
            (root / "class/dmi/id").mkdir(parents=True)
            (root / "class/dmi/id/product_name").write_text("Predator PH315-52")
            with self.assertRaises(control.Denied):
                control.destination(root, "battery", "1")

    def test_daemon_calls_are_fixed_and_read_back(self):
        from unittest.mock import Mock
        from gi.repository import Gio, GLib
        desktop = control.Desktop.__new__(control.Desktop)
        desktop.gio, desktop.glib = Gio, GLib
        desktop.active = lambda: True
        desktop.bus = Mock()
        from unittest.mock import patch
        responses = [[control.PPD[0]], ":1.22", 0,
                     {"Profiles": [{"Profile": "power-saver"}], "ActiveProfile": "power-saver"},
                     ":1.22", None, "power-saver"]
        desktop.bus.call_sync.side_effect = [Mock(unpack=lambda v=v: (v,)) for v in responses]
        with tempfile.TemporaryDirectory() as tmp, patch.object(control, "SYS", Path(tmp)):
            dmi = Path(tmp) / "class/dmi/id"
            dmi.mkdir(parents=True)
            (dmi / "sys_vendor").write_text("Example")
            result = desktop.dispatch(dict(op="service_profile", mode="Quiet"))
            self.assertEqual(result, "confirmed")
        calls = desktop.bus.call_sync.call_args_list
        self.assertEqual([c.args[3] for c in calls],
                         ["ListNames", "GetNameOwner", "GetConnectionUnixUser", "GetAll",
                          "GetNameOwner", "Set", "Get"])
        self.assertTrue(all(c.args[6] == Gio.DBusCallFlags.NO_AUTO_START for c in calls))
        self.assertEqual(calls[-2].args[0], ":1.22")
        self.assertEqual(calls[-2].args[4].unpack(),
                         ("org.freedesktop.UPower.PowerProfiles", "ActiveProfile", "power-saver"))
        with self.assertRaises(control.Denied):
            desktop.dispatch(dict(op="service_profile", mode="Turbo"))

    def test_setup_stages_immutable_data_without_privileged_execution(self):
        from unittest.mock import Mock
        tool = runpy.run_path(str(Path(__file__).resolve().parents[1] / "setup-helper.py"))
        state = tool["install"].__globals__
        target = tool["FILES"][1][1]
        content = tool["source"]("control.py")
        def verify(args, stdin):
            self.assertEqual(args[0], "/usr/bin/install")
            self.assertEqual(args[-2:], ["/dev/stdin", str(target)])
            self.assertEqual(os.read(stdin, len(content)), content)
            with self.assertRaises(PermissionError):
                os.write(stdin, b"x")
        state["elevate"] = Mock(side_effect=verify)
        tool["install"](content, target, 0o755)
        state["elevate"].assert_called_once()
        state["trusted"] = lambda *args: True
        state["elevate"] = Mock()
        state["print"] = Mock()
        with patch("os.geteuid", return_value=1000), patch("os.path.lexists", return_value=False):
            tool["main"]("remove")
        self.assertEqual([c.args[0] for c in state["elevate"].call_args_list],
                         [["/usr/bin/unlink", str(item[1])] for item in reversed(tool["FILES"])])
