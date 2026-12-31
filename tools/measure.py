"""Run on a private display. No control requests."""
import time
start = time.perf_counter()
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vane.ui import Vane, Window, GLib, session, config
from gi.repository import Gio


def forbidden(*_):
    raise AssertionError("No authorization, change or setup in benchmarks")


def rss():
    status = Path("/proc/self/status").read_text()
    return int(status.split("VmRSS:")[1].split()[0]) / 1024


def spin(ms):
    loop = GLib.MainLoop()
    GLib.timeout_add(ms, loop.quit)
    loop.run()


config.load = lambda: config.clean({"version": 1, "startup": False, "interval": 2})
config.save = lambda data: None
session.Session.start = session.Session.request = Window.setup = forbidden
app = Vane()
app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
app.register()
app.activate()
win = app.window
while not win.state and time.perf_counter() - start < 12:
    spin(5)
assert win.state
print("First populated window including imports (ms)", round((time.perf_counter() - start) * 1000), flush=True)
spin(1500)
if "--minimize" in sys.argv:
    win.minimize()
win.pause_monitor()
spin(2200)
cpu, wall = time.process_time(), time.perf_counter()
spin(10000)
print("Paused CPU % of one logical CPU", round(100*(time.process_time()-cpu)/(time.perf_counter()-wall), 3), flush=True)
win.pause_monitor()
spin(3000)
latencies = []
worker = win.read_hardware


def measured(kb):
    before = time.perf_counter()
    worker(kb)
    latencies.append(1000*(time.perf_counter()-before))


win.read_hardware = measured
cpu, wall = time.process_time(), time.perf_counter()
for i in range(7):
    if i:
        spin(30000)
    print(round(time.perf_counter() - wall), "s RSS MiB", round(rss(), 2), flush=True)
print("Monitoring CPU % of one logical CPU", round(100*(time.process_time()-cpu)/(time.perf_counter()-wall), 3))
print("Worker count, median, p95 ms", len(latencies), round(statistics.median(latencies), 2),
      round(statistics.quantiles(latencies, n=20)[-1], 2))
win.close()
