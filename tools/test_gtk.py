"""Run all tests on a private GTK Broadway display as an unprivileged user."""
import os
from pathlib import Path
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def main():
    if os.geteuid() == 0:
        raise SystemExit("Run the test suite as your normal user")
    with tempfile.TemporaryDirectory(prefix="vane-test-", dir="/tmp") as home:
        env = dict(os.environ, XDG_RUNTIME_DIR=home, TMPDIR=home, HOME=home,
                   XDG_CONFIG_HOME=home + "/config", XDG_DATA_HOME=home + "/data",
                   XDG_CACHE_HOME=home + "/cache", DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent",
                   GDK_BACKEND="broadway", GSK_RENDERER="broadway", BROADWAY_DISPLAY=":103",
                   GTK_A11Y="none", GSETTINGS_BACKEND="memory", VANE_TEST_GTK="1")
        with subprocess.Popen(["gtk4-broadwayd", "-u", home + "/http", ":103"], env=env) as server:
            try:
                time.sleep(0.4)
                if server.poll() is not None:
                    raise SystemExit("Unable to start GTK Broadway")
                return subprocess.call(["/usr/bin/python3", "-B", "-m", "unittest",
                                        "discover", "-s", "tests"], cwd=ROOT, env=env)
            finally:
                server.terminate()


if __name__ == "__main__":
    raise SystemExit(main())
