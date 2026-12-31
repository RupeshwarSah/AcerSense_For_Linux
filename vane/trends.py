"""Session-only graphs and utilization summary."""
from .dashboard import Plot, fmt
from .widgets import Gtk, V, box, label, button, space, toggle


class Resources(Gtk.Box):
    def __init__(self):
        super().__init__(spacing=12, homogeneous=True)
        self.fields = {}
        for title in ("Memory", "Storage  /", "CPU package", "Battery power"):
            value = label(style="value")
            self.append(box(label(title, "muted"), value, gap=4, vertical=True, style="aux"))
            self.fields[title] = value

    def refresh(self, snap):
        data = snap.metrics
        for (title, field), key in zip(self.fields.items(),
                                       ("memory_usage", "storage_usage", "cpu_power", "battery1_power")):
            value = data.get(key)
            field.get_parent().set_visible(value is not None)
            if value is not None:
                text = fmt(value, "%" if key.endswith("usage") else " W", 1)
                if key == "storage_usage":
                    text = f"{data['storage_used']:.0f} / {data['storage_total']:.0f} GiB"
                field.set_text(text)


class Trends(Gtk.Box):
    def __init__(self, window):
        super().__init__(orientation=V, spacing=16)
        self.window, self.cards, self.tabs = window, {}, {}
        tabs = box(style="presets")
        for n in (1, 5, 15):
            self.tabs[n] = button(label(f"{n} min"), lambda t=n: self.select(t), "preset")
            tabs.append(self.tabs[n])
        self.append(box(label("Session history", "heading"), space(), tabs))
        self.append(label("Only available readings are plotted. Gaps indicate missing samples. "
                          "Closing Vane clears this history.", "muted", wrap=True))
        self.grid = Gtk.Grid(column_spacing=12, row_spacing=12, column_homogeneous=True)
        self.append(self.grid)

    def select(self, minutes):
        self.window.history.select(minutes)
        self.refresh()

    def refresh(self):
        win = self.window
        for n, tab in self.tabs.items():
            toggle(tab, "chosen", n == win.config["minutes"])
        if not win.state:
            return
        snap = win.snapshot
        keys = [("cpu_temp", "CPU temperature"), ("cpu_usage", "CPU load"),
                ("memory_usage", "Memory"), ("cpu_power", "CPU package")]
        for key in sorted(snap.metrics):
            if key.startswith("gpu") and key.split("_")[-1] in ("temp", "usage", "power"):
                gpu, metric = key.split("_")
                keys.append((key, f"GPU {gpu[3:]} · " + {"temp": "Temperature", "usage": "Load",
                                                        "power": "Power"}[metric]))
            if key.startswith("battery") and key.endswith("_power"):
                keys.append((key, "Battery " + key[7:-6] + " · Power"))
        for n, fan in enumerate(win.state.fans[:64], 1):
            keys.append((f"fan{n}_rpm", fan.name))
        for key, title in keys:
            value = getattr(snap, key, snap.metrics.get(key))
            if key.startswith("fan"):
                value = win.state.fans[int(key[3:-4]) - 1].rpm
            if value is None or key in self.cards:
                continue
            plot, number = Plot(), label(style="accent")
            idx = len(self.cards)
            self.grid.attach(box(box(label(title, "fan-name", wrap=True), space(), number), plot,
                                 vertical=True, gap=10, style="card"), idx % 2, idx // 2, 1, 1)
            self.cards[key] = plot, number
        for key, (plot, number) in self.cards.items():
            metric = key.split("_")[-1]
            plot.update(win.monitor.history, metric, win, (key,))
            values = plot.lines[0]
            value = values[-1][1] if values else None
            if metric == "temp" and win.config["unit"] == "°F" and value is not None:
                value = 32 + value * 1.8
            number.set_text(fmt(value, {"usage": "%", "temp": win.config["unit"],
                                        "rpm": " RPM", "power": " W"}[metric], int(metric == "power")))
