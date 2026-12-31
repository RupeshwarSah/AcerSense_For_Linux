"""Exercise a real Bash pseudo-terminal with an isolated, fake sudo."""

import os
from pathlib import Path
import pty
import select
import subprocess
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from vane import hardware as hw, terminal


class TerminalTest(unittest.TestCase):
    def test_ptyxis_arguments(self):
        with patch("shutil.which", side_effect=lambda name: "/usr/bin/" + name):
            args = terminal.terminal_args(hw.FAN_FILES[0], (42, 77))
        self.assertEqual(args[:4], ["/usr/bin/ptyxis", "--new-window", "--", "/usr/bin/bash"])
        self.assertEqual(args[-3], hw.fan_command(hw.FAN_FILES[0], (42, 77)))

    def test_no_terminal(self):
        with patch("shutil.which", side_effect=lambda name: name if name == "bash" else None):
            with self.assertRaisesRegex(RuntimeError, "Copy"):
                terminal.terminal_args(hw.FAN_FILES[0], (0, 0))

    def run_prompt(self, key):
        path = hw.FAN_FILES[0]
        command = hw.fan_command(path, (42, 77))
        with TemporaryDirectory() as tmp:
            stub = Path(tmp) / "sudo"
            stub.write_text('#!/bin/sh\nread pair\necho "$pair $*" > "$LOG"\n')
            stub.chmod(0o700)
            log = Path(tmp) / "result"
            master, slave = pty.openpty()
            try:
                proc = subprocess.Popen(["/bin/bash", "--norc", "-c", terminal.PROMPT,
                                         "vane", command, "42,77", str(path)],
                                        stdin=slave, stdout=slave, stderr=slave,
                                        env={"PATH": tmp, "LOG": str(log), "TERM": "dumb",
                                             "COLUMNS": "180", "INPUTRC": "/dev/null"})
                try:
                    buf = b""
                    end = time.monotonic() + 3
                    while time.monotonic() < end and command.encode() not in buf:
                        if select.select([master], [], [], 0.1)[0]:
                            buf += os.read(master, 4096)
                    self.assertIn(command.encode(), buf)
                    self.assertFalse(log.exists(), "A write was attempted before Enter")
                    os.write(master, key)
                    proc.wait(timeout=3)
                    return log.read_text().strip() if log.exists() else None
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
            finally:
                os.close(master)
                os.close(slave)

    def test_wait_then_enter(self):
        self.assertEqual(self.run_prompt(b"\n\n"), f"42,77 tee {hw.FAN_FILES[0]}")

    def test_edited_command_cannot_run(self):
        self.assertIsNone(self.run_prompt(b"x\n\n"))

    def test_cancel(self):
        self.assertIsNone(self.run_prompt(b"\x15\x04"))
