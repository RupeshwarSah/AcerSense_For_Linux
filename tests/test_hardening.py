"""V5 IPC regression tests. Anonymous pipes and fake executors only."""
import json
import os
import select
from threading import Thread
import unittest
from unittest.mock import Mock, patch

from helper import control
from vane import session
from vane.backends import power

FAN = dict(op="fan", cpu=48, gpu=61, confirmed=False)


class Boundary(unittest.TestCase):
    def test_strict_responses(self):
        self.assertEqual(session.reply(b'{"ready":1}\n'), {"ready": 1})
        for line in (b'{"ready":true}', b'{"ready":1.0}', b'{"id":1,"ready":1}',
                     b'{"error":null}', b'{"error":"\\n"}', b'{"status":"unknown"}',
                     b'{"status":"confirmed","error":"ignored"}', b'{"status":"submitted","id":false}',
                     b'{"status":"confirmed","status":"confirmed"}', b'{"error":"x","other":1}',
                     b'{"ready":1}\n{"ready":1}', b'{"error":"\xff"}', b'{"error":"x"}' + b' ' * 512):
            with self.subTest(line=line), self.assertRaises(ValueError):
                session.reply(line + b'\n')
        with self.assertRaises(ValueError):
            session.reply(b'{"ready":1}')

    def test_numbered_parser(self):
        for data in (FAN, FAN | {"id": True}, FAN | {"id": 0}, FAN | {"id": 2},
                     FAN | {"id": 1, "path": "../other"}, FAN | {"id": 1, "op": "unknown"},
                     FAN | {"id": 1, "backend": "shell"}, FAN | {"id": 1, "cpu": 42.5}):
            with self.subTest(data=data), self.assertRaises(control.Denied):
                control.decode(json.dumps(data).encode("ascii"), 1)

    def test_flood_budget_and_preset_burst(self):
        read, send = os.pipe()
        receive, write = os.pipe()
        parent, shutdown = os.pipe()
        for fd in (read, send, receive, write, parent, shutdown):
            self.addCleanup(os.close, fd)
        execute = Mock(return_value="confirmed")
        def response():
            self.assertTrue(select.select([receive], [], [], 2)[0])
            return session.reply(os.read(receive, 513))
        with patch.object(control.time, "clock_gettime", return_value=10.0):
            worker = Thread(target=control.serve, args=(read, write, parent, lambda: True, execute),
                            kwargs={"numbered": True}, daemon=True)
            worker.start()
            try:
                self.assertEqual(response(), {"ready": 1})
                for i in range(1, 12):
                    os.write(send, json.dumps(dict(FAN, id=i)).encode("ascii") + b"\n")
                    result = response()
                    self.assertEqual(result["id"], i)
                    if i <= 10:
                        self.assertEqual(result["status"], "confirmed")
                    else:
                        self.assertIn("Too many", result["error"])
                self.assertEqual(execute.call_count, 10)
                execute.assert_called_with(FAN)
            finally:
                os.write(shutdown, b"x")
                worker.join(2)
            self.assertFalse(worker.is_alive())

    def test_replaced_display_and_lost_parent(self):
        desktop = control.Desktop.__new__(control.Desktop)
        desktop.path, desktop.user_path = "/display", "/user"
        desktop.properties = Mock(return_value={"Display": ("2", "/different")})
        self.assertFalse(desktop.active())
        desktop.properties.side_effect = [{"Display": ("1", "/display")}, {}]
        desktop.peer = Mock()
        desktop.peer.poll.return_value = [(0, select.POLLHUP)]
        self.assertFalse(desktop.active())

    def test_pipes_must_be_distinct_owned_and_directional(self):
        pipes = (os.pipe(), os.pipe())
        for pair in pipes:
            for fd in pair:
                self.addCleanup(os.close, fd)
        def check(first, second, uid):
            fds = (first, second)
            original = os.fstat
            flags = control.fcntl.fcntl
            with patch("os.fstat", side_effect=lambda fd: original(fds[fd])), \
                 patch("os.readlink", return_value="pipe:[1]"), \
                 patch.object(control.fcntl, "fcntl", side_effect=lambda fd, cmd: flags(fds[fd], cmd)):
                control.check_pipes(uid)
        a, b = pipes[0]
        c, d = pipes[1]
        check(a, d, os.getuid())
        for args in ((a, b, os.getuid()), (a, c, os.getuid()), (a, d, os.getuid() + 1)):
            with self.assertRaises(control.Denied):
                check(*args)


class Correlation(unittest.TestCase):
    def setUp(self):
        self.client = session.Session(Mock())
        self.client.child = self.child = Mock()
        self.client.generation = "current"
        self.done = Mock()
        for name, result in (("installation", "current"), ("GLib.timeout_add_seconds", 0)):
            mock = patch("vane.session." + name, return_value=result)
            mock.start()
            self.addCleanup(mock.stop)
        self.client.receive(self.child, {"ready": 1})

    def test_stale_success_cannot_confirm_a_second_change(self):
        self.client.request(FAN, self.done)
        sent = self.child.stdin.write.call_args.args[0]
        self.assertEqual(control.decode(sent[:-1], 1), FAN)
        self.client.receive(self.child, {"status": "confirmed", "id": 1})
        self.done.assert_called_once_with("confirmed", "")
        self.done.reset_mock()
        self.client.request(FAN, self.done)
        self.client.timeout(self.child, 1)
        self.assertTrue(self.client.unlocked)
        self.client.receive(self.child, {"status": "confirmed", "id": 1})
        self.assertFalse(self.client.unlocked)
        self.done.assert_called_once()
        self.assertTrue(self.done.call_args.args[1])

    def test_dropped_response_and_late_success(self):
        self.client.request(FAN, self.done)
        self.client.timeout(self.child, 1)
        self.client.receive(self.child, {"status": "confirmed", "id": 1})
        self.done.assert_called_once()
        self.assertIn("timed out", self.done.call_args.args[1])
        self.assertFalse(self.client.unlocked)

    def test_reject_unconfirmed_fan_response(self):
        self.client.request(FAN, self.done)
        self.client.receive(self.child, {"status": "submitted", "id": 1})
        self.assertFalse(self.client.unlocked)
        self.assertTrue(self.done.call_args.args[1])

    def test_hold_only_blocks_profile_for_legacy(self):
        managers = power.Managers((power.PPD[0],), "A power profile is held or inhibited")
        def inspect(managers):
            state = Mock()
            state.report.permits.side_effect = lambda op: not managers.problem
            state.blocked.return_value = ""
            return state
        with patch("vane.backends.acer.local_v1_compatible", return_value=True), \
             patch("vane.hardware.read", return_value="1"), \
             patch("vane.hardware.inspect_system", side_effect=inspect), \
             patch("vane.backends.power.discover", return_value=managers) as fresh:
            self.assertTrue(session.legacy_ready(FAN))
            self.assertTrue(session.legacy_ready({"op": "battery", "enabled": True}))
            self.assertFalse(session.legacy_ready({"op": "profile", "mode": "Balanced"}))
            self.assertEqual(fresh.call_count, 3)
