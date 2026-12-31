"""Accelerated retention check using synthetic data. No hardware access."""
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vane.monitor import History, Snapshot


def memory():
    return int(Path("/proc/self/status").read_text().split("VmRSS:")[1].split()[0]) / 1024


history = History()
start = time.monotonic()
for i in range(86401):
    load = float(i % 100)
    history.append(Snapshot(at=i, cpu_usage=load, gpu_temp=50, cpu_temp=60,
                            fan_rpm=(2100, 1870), metrics={"memory_usage": load, "battery1_power": 11,
                                                          "gpu1_power": 20, "cpu_power": 31}),
                   2100, 1870, gap=i % 5000 == 0)
    if i in (900, 3600, 43200, 86400):
        points = len(history.series("memory_usage", 900))
        print(i, "simulated seconds", points, "retained points", round(memory(), 2), "MiB RSS")
        assert 900 <= points <= 902
print("Elapsed seconds", round(time.monotonic() - start, 3))
