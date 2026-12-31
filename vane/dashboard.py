"""Read-only dashboard components, bounded history plots and battery controls."""
import math
import sys
import cairo
import gi

gi.require_version("Graphene", "1.0")
from gi.repository import Gtk, Gdk, GLib, Graphene, Pango
from .art import ICE, IRIS, Rotor
from .widgets import box, button, label, space, toggle, CENTER, V


def fmt(v, suffix="", precision=0):
    return "—" if v is None else f"{v:,.{precision}f}{suffix}"


def temp(v, unit):
    if v is None:
        return "—"
    return fmt(v if unit == "°C" else 32 + v * 1.8, " " + unit)


def row(name, value):
    return box(label(name, "muted"), space(), value, gap=8)


class Plot(Gtk.Widget):
    """Both series use one Y axis. Missing points break the line."""
    def __init__(self):
        super().__init__(hexpand=True)
        self.lines = ()
        self.light = False

    def do_measure(self, axis, size):
        return (100, 160, -1, -1) if axis == Gtk.Orientation.HORIZONTAL else (105, 105, -1, -1)

    def update(self, history, key, window, series=None):
        self.seconds = 60 * window.config["minutes"]
        names = series or ("cpu_" + key, "gpu_" + key)
        self.lines = [history.series(name, self.seconds) for name in names]
        self.light = window.has_css_class("light")
        self.maxgap = max(window.config["interval"] * 2.5, 5)
        self.maximum, self.floor = 100, 0
        if key == "power":
            peak = max((v or 0 for line in self.lines for _, v in line), default=0)
            self.maximum = max(10, math.ceil(peak / 10) * 10)
        if key == "rpm":
            peak = max((v or 0 for line in self.lines for _, v in line), default=0)
            self.maximum = max(3000, math.ceil(peak / 1000) * 1000)
        if key == "temp":
            self.maximum = 110
            if window.config["unit"] == "°F":
                self.floor, self.maximum = 32, 230
        self.queue_draw()

    def do_snapshot(self, snapshot):
        if not self.lines:
            return
        w, h = self.get_width(), self.get_height()
        if not w or not h:
            return
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w * 2, h * 2)
        ctx = cairo.Context(surface)
        ctx.scale(2, 2)
        ctx.select_font_face("Ubuntu Sans")
        ctx.set_font_size(11)
        rgb = (.26, .32, .39) if self.light else (.65, .72, .81)
        left, right = 34, w - 5
        for i in range(3):
            y = 9 + 35 * i
            ctx.set_source_rgb(*rgb)
            ctx.move_to(0, y + 4)
            ctx.show_text(str(round(self.maximum * (1 - i / 2) + self.floor)))
            ctx.set_source_rgba(*rgb, .20)
            ctx.set_line_width(1)
            ctx.move_to(left, y)
            ctx.line_to(right, y)
            ctx.stroke()
        ctx.set_source_rgb(*rgb)
        ctx.move_to(left, 100)
        ctx.show_text(f"−{self.seconds // 60} min")
        ctx.move_to(right - 23, 100)
        ctx.show_text("Now")
        colors = ((.01, .46, .44), (.40, .26, .86)) if self.light else (ICE, IRIS)
        for line, color in zip(self.lines, colors):
            ctx.set_source_rgb(*color)
            ctx.set_line_width(2)
            ctx.set_line_join(cairo.LINE_JOIN_ROUND)
            last = None
            for age, value in line:
                if value is None:
                    last = None
                    continue
                if self.floor:
                    value *= 1.8
                x = right - (right - left) * age / self.seconds
                y = 79 - min(1, max(0, value / self.maximum)) * 70
                if last is None or last - age > self.maxgap:
                    ctx.move_to(x, y)
                    ctx.line_to(x + .2, y)
                else:
                    ctx.line_to(x, y)
                last = age
            ctx.set_line_cap(cairo.LINE_CAP_ROUND)
            ctx.stroke()
            if last is not None:
                ctx.arc(x, y, 2.9, 0, math.tau)
                ctx.fill()
        surface.flush()
        form = (Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED if sys.byteorder == "little"
                else Gdk.MemoryFormat.A8R8G8B8_PREMULTIPLIED)
        texture = Gdk.MemoryTexture.new(w*2, h*2, form, GLib.Bytes.new(bytes(surface.get_data())),
                                        surface.get_stride())
        bounds = Graphene.Rect()
        bounds.init(0, 0, w, h)
        snapshot.append_texture(texture, bounds)


class HistoryPanel(Gtk.Box):
    def __init__(self, window):
        super().__init__(orientation=V, spacing=12)
        self.window = window
        self.tabs = {}
        self.plots = {}
        self.units = {}
        group = box(style="presets")
        for n in (1, 5, 15):
            tab = button(label(f"{n} min"), lambda t=n: self.select(t), "preset")
            group.append(tab)
            self.tabs[n] = tab
        self.append(box(label("History", "heading"), label("●  CPU", "accent"),
                        label("●  GPU", "violet"), space(), group, gap=16))
        plots = box(gap=12, homogeneous=True)
        for key, title in (("temp", "Temperature"), ("usage", "Utilization"), ("rpm", "Fan speed")):
            self.plots[key] = plot = Plot()
            self.units[key] = unit = label(style="muted")
            plots.append(box(box(label(title, "fan-name"), space(), unit), plot, vertical=True,
                             gap=10, style="card"))
        self.append(plots)
        self.append(label("Gaps indicate missing readings. History resets when Vane closes.", "muted"))

    def select(self, minutes):
        self.window.config["minutes"] = minutes
        self.window.save_config()
        self.refresh()

    def refresh(self):
        for n, tab in self.tabs.items():
            toggle(tab, "chosen", n == self.window.config["minutes"])
        for key, plot in self.plots.items():
            self.units[key].set_text({"temp": self.window.config["unit"], "usage": "%", "rpm": "RPM"}[key])
            plot.update(self.window.monitor.history, key, self.window)


class DeviceCard(Gtk.Box):
    def __init__(self, cpu):
        super().__init__(orientation=V, spacing=10)
        self.cpu = cpu
        self.add_css_class("card")
        self.add_css_class("ice" if cpu else "iris")
        self.model = label(style="power", ellipsize=Pango.EllipsizeMode.END, hexpand=True)
        self.append(box(label("CPU" if cpu else "GPU", "value"), self.model, gap=12))
        self.temp = label("—", "speed")
        self.usage = label("—", "fan-name", valign=CENTER)
        self.append(box(self.temp, space(), self.usage, gap=12))
        self.bar = Gtk.ProgressBar()
        self.append(self.bar)
        self.details = label(style="muted", wrap=True)
        self.append(self.details)

    def refresh(self, snap, unit):
        name = snap.cpu_model if self.cpu else snap.gpu_model
        self.model.set_text(name or "Unavailable")
        self.model.set_tooltip_text(name)
        self.temp.set_text(temp(snap.cpu_temp if self.cpu else snap.gpu_temp, unit))
        usage = snap.cpu_usage if self.cpu else snap.gpu_usage
        self.usage.set_text(fmt(usage, "% load") if self.cpu or snap.gpu_state == "Active" else snap.gpu_state)
        self.bar.set_fraction((usage or 0) / 100)
        if self.cpu:
            text = (f"{fmt(snap.cpu_mhz, ' MHz')}    ·    Min {temp(snap.cpu_min, unit)}"
                    f"    ·    Max {temp(snap.cpu_max, unit)}")
        elif snap.gpu_state == "Inactive":
            text = "GPU asleep. Monitoring resumes when active."
        else:
            text = (f"{snap.gpu_state}    ·    VRAM {fmt(snap.gpu_used)} / {fmt(snap.gpu_total)} MiB"
                    f"    ·    {fmt(snap.gpu_power, ' W', 1)}")
        self.details.set_text(text)


class Overview(Gtk.Box):
    def __init__(self, window, profiles):
        super().__init__(orientation=V, spacing=17)
        self.window = window
        self.cpu, self.gpu = DeviceCard(True), DeviceCard(False)
        self.append(box(self.cpu, self.gpu, gap=14, homogeneous=True))
        self.expander = Gtk.Expander(label="Core temperatures")
        self.cores = Gtk.Grid(column_homogeneous=True, column_spacing=16, row_spacing=10,
                              margin_top=14, margin_bottom=8)
        self.expander.set_child(self.cores)
        self.core_list = []
        self.append(self.expander)
        self.append(profiles)
        self.mode = label(style="accent")
        self.cooling_link = button(label("Fan controls  →"), lambda: window.navigate("Cooling"))
        self.cooling_head = label("Cooling", "heading")
        self.append(box(self.cooling_head, self.mode, space(), self.cooling_link, gap=12))
        self.speed = []
        self.rotors = []
        tiles = box(homogeneous=True, gap=14)
        for color in (ICE, IRIS):
            rotor = Rotor(color)
            rotor.set_pixel_size(62)
            name = label(style="muted", ellipsize=Pango.EllipsizeMode.END)
            speed = label(style="mid")
            self.speed.append((name, speed))
            self.rotors.append(rotor)
            tiles.append(box(rotor, box(name, speed, vertical=True, gap=2, valign=CENTER),
                             gap=12, style="card"))
        self.bat = label(style="mid")
        self.charge = label(style="muted")
        self.battery_bar = Gtk.ProgressBar()
        tiles.append(box(self.charge, self.bat, self.battery_bar, gap=6, vertical=True, style="card"))
        self.append(tiles)
        actions = box(style="presets")
        for name in ("Automatic", "Custom", "High"):
            actions.append(button(label(name), lambda n=name: window.prepare(n), "preset"))
        self.actions = actions
        self.append(box(label("Prepare a fan mode", "muted"), space(), actions, gap=10))

    def refresh(self, state, snap, mode, unit):
        self.cpu.refresh(snap, unit)
        self.gpu.set_visible(bool(snap.gpu_model))
        self.gpu.refresh(snap, unit)
        self.expander.set_visible(bool(snap.cores))
        if len(self.core_list) != len(snap.cores):
            for child in self.core_list:
                self.cores.remove(child)
            self.core_list = []
            for i, _ in enumerate(snap.cores):
                item = label(style="power")
                self.cores.attach(item, i % 4, i // 4, 1, 1)
                self.core_list.append(item)
        for item, (name, t) in zip(self.core_list, snap.cores):
            item.set_text(f"{name}    {temp(t, unit)}")
        self.cooling_link.set_visible(bool(state.fans))
        self.cooling_link.get_child().set_text("Fan controls  →" if state.controller else "Fan readings  →")
        self.cooling_head.set_text("Cooling" if state.fans else "Power")
        self.mode.set_text(mode if state.controller else "Monitor only" if state.fans else "")
        self.cooling_head.get_parent().set_visible(bool(state.fans or snap.battery))
        for i, ((name, speed), rotor) in enumerate(zip(self.speed, self.rotors)):
            fan = state.fans[i] if i < len(state.fans) else None
            rotor.get_parent().set_visible(fan is not None)
            name.set_text(fan.name if fan else "No sensor")
            speed.set_text(fmt(fan.rpm, " RPM") if fan else "—")
            rotor.update(None, bool(fan and fan.rpm))
        b = snap.battery
        self.bat.get_parent().set_visible(b is not None)
        self.actions.get_parent().set_visible(state.applied is not None)
        self.bat.set_text(fmt(b.percent, "%") if b else "—")
        self.charge.set_text("Battery  ·  " + (b.status if b else "Unavailable"))
        self.battery_bar.set_fraction((b.percent or 0) / 100 if b else 0)
        self.actions.set_sensitive(state.applied is not None)


class BatteryPage(Gtk.Box):
    def __init__(self, window):
        super().__init__(orientation=V, spacing=16)
        self.window = window
        self.charge = label(style="speed")
        self.status = label(style="power")
        self.bar = Gtk.ProgressBar(hexpand=True, valign=CENTER)
        self.bar.add_css_class("battery")
        self.append(box(box(self.charge, self.status, vertical=True), self.bar, gap=24, style="card"))
        self.protection = Gtk.Switch(valign=CENTER)
        self.protection.update_property([Gtk.AccessibleProperty.LABEL], ["Limit charging to 80%"])
        self.protection.connect("state-set", self.change)
        self.syncing = False
        self.state = label(style="accent")
        self.explain = label(style="muted", wrap=True)
        self.append(box(box(label("Battery Protection", "heading"), self.state, space(),
                            label("Limit charging to 80%"), self.protection, gap=14),
                        self.explain, vertical=True, gap=10, style="card"))
        self.title = label(style="heading")
        self.append(self.title)
        self.fields = {}
        grid = Gtk.Grid(column_homogeneous=True, column_spacing=14, row_spacing=14)
        for i, name in enumerate(("Battery health", "Cycle count", "Power", "Current capacity",
                                  "Full charge", "Design capacity", "AC adapter", "Estimated time")):
            val = label("—", "mid")
            grid.attach(box(label(name, "muted"), val, gap=6, vertical=True, style="card"),
                        i % 3, i // 3, 1, 1)
            self.fields[name] = val
        self.append(grid)
        self.append(label("Health compares full-charge capacity with design capacity. A dash means no reliable reading.",
                          "muted", wrap=True))

    def change(self, widget, active):
        if self.syncing:
            return False
        self.window.submit({"op": "battery", "enabled": active}, "Charging protection updated.")
        self.syncing = True
        widget.set_active(widget.get_state())
        self.syncing = False
        return True

    def refresh(self, state, snap, unlocked):
        from .monitor import Battery
        b = snap.battery or Battery()
        self.charge.set_text(fmt(b.percent, "%"))
        self.bar.set_fraction((b.percent or 0) / 100)
        self.status.set_text(b.status if snap.battery else "No battery detected")
        self.title.set_text(b.name or "Battery details")
        unit = " " + b.unit
        precision = int(b.unit == "Wh")
        eta = f"{b.minutes // 60} h {b.minutes % 60} min" if b.minutes else "—"
        values = (fmt(b.health, "%", 1), fmt(b.cycles), fmt(b.watts, " W", 1),
                  fmt(b.now, unit, precision), fmt(b.full, unit, precision), fmt(b.design, unit, precision),
                  {True: "Connected", False: "Disconnected", None: "—"}[state.ac], eta)
        for item, value in zip(self.fields.values(), values):
            item.set_text(value)
        self.syncing = True
        self.protection.set_active(bool(state.limiter))
        self.protection.set_state(bool(state.limiter))
        self.syncing = False
        self.state.set_text({None: "Unavailable", True: "On", False: "Off"}[state.limiter])
        self.protection.set_sensitive(unlocked and state.limiter is not None)
        self.explain.set_text(
            "An 80% limit can reduce wear when you often use AC power. Turn it off to resume normal charging."
            if state.limiter is not None else "The driver did not report a supported 80% charge limit.")


class SettingsPage(Gtk.Box):
    def __init__(self, window):
        from . import __version__
        super().__init__(orientation=V, spacing=14)
        self.window = window

        def preference(name, key, values, suffix=""):
            strings = [f"{n}{suffix}" for n in values]
            menu = Gtk.DropDown.new_from_strings(strings)
            menu.update_property([Gtk.AccessibleProperty.LABEL], [name])
            menu.set_selected(values.index(window.config[key]))
            menu.connect("notify::selected", lambda w, _: window.preference(key, values[w.get_selected()]))
            return row(name, menu)

        self.append(box(label("Appearance & monitoring", "fan-name"),
                        preference("Theme", "theme", ["System", "Dark", "Light"]),
                        preference("Refresh interval", "interval", [1, 2, 5, 10], " s"),
                        preference("Temperature units", "unit", ["°C", "°F"]),
                        vertical=True, gap=8, style="card"))
        auto = Gtk.Switch(active=window.config["startup"], valign=CENTER)
        auto.update_property([Gtk.AccessibleProperty.LABEL], ["Unlock on startup"])
        auto.connect("notify::active", lambda w, _: window.preference("startup", w.get_active()))
        self.action = button(label("Unlock"), window.authorize)
        self.install = button(label("Set up helper"), window.setup, "primary")
        self.info = label(style="muted", wrap=True, selectable=True)
        self.helper = label(style="muted", wrap=True, selectable=True)
        self.security = label(style="power", selectable=True, wrap=True)
        self.append(box(box(label("Security", "fan-name"), space(), self.action, self.install, gap=8),
                        row("Request authentication on startup", auto), self.helper, self.security,
                        box(style="divider"), self.info, vertical=True, gap=10, style="card"))
        self.driver_title = label(style="mid", wrap=True)
        self.observed = label(style="power", wrap=True, selectable=True)
        self.eligible = label(style="power", wrap=True, selectable=True)
        self.driver_details = label(style="muted", wrap=True, selectable=True)
        self.docs = Gtk.LinkButton.new_with_label(
            "https://github.com/0x7375646F/Linuwu-Sense", "Linuwu-Sense documentation ↗")
        self.advice = label(style="muted", wrap=True, selectable=True)
        self.hardware = box(
            box(label("Hardware & Drivers", "accent"), self.driver_title, self.driver_details,
                gap=10, vertical=True, style="card"),
            box(box(label("Monitoring", "fan-name"), self.observed, gap=10, style="card", vertical=True),
                box(label("Hardware controls", "fan-name"), self.eligible, gap=10, style="card", vertical=True),
                gap=14, homogeneous=True),
            box(
                        label("Optional drivers & utilities", "fan-name"), self.advice, self.docs,
                        label("Links open external documentation. Vane never installs vendor software.", "muted", wrap=True),
                        vertical=True, gap=12, style="card"), vertical=True, gap=16, valign=Gtk.Align.START)
        restore = Gtk.Switch(active=window.config["restore"], valign=CENTER)
        restore.connect("notify::active", lambda w, _: window.preference("restore", w.get_active()))
        self.restore_card = box(row("Restore automatic fans on normal exit", restore),
            label("Only for unchanged targets applied by Vane during this unlocked session on the same power source. "
                  "Changes can persist after locking, a crash or a power loss.", "muted", wrap=True),
            vertical=True, gap=6, style="card")
        self.append(self.restore_card)
        self.append(button(label("Hardware & Drivers  →"), lambda: window.navigate("Hardware")))
        self.advanced = Gtk.Expander(label="Advanced settings   ·   Fan command & diagnostics")
        self.advanced.set_child(window.build_console())
        self.append(self.advanced)
        self.append(box(label("About Vane", "fan-name"), label(f"Version {__version__}", "accent"),
                        label("Independent Linux hardware utility  ·  Local monitoring only", "muted",
                              wrap=True), gap=14, style="card"))

    def refresh(self, state, kb):
        self.restore_card.set_visible(bool(state.controller))
        self.action.get_child().set_text(self.window.auth_button.get_child().get_text())
        self.install.set_visible(not self.window.available)
        self.install.set_sensitive(not self.window.installing and not self.window.session.child)
        self.action.set_visible(self.window.available)
        self.helper.set_text("Each session needs administrator authentication. Locking the desktop ends access."
                             if self.window.available else
                             "Setup requires two root-owned files. Monitoring works without them.")
        if state.report:
            access = "Unlocked" if self.window.session.unlocked else "Locked"
            report = state.report
            self.driver_title.set_text(state.model)
            overview = [f"Linux {report.kernel}   ·   {report.driver}   ·   {report.revision or 'Unknown revision'}",
                        f"Hardware access   ·   {access}"]
            overview.extend(report.issues)
            self.driver_details.set_text("\n".join(overview))
            titles = {"rpm": "Fan RPM", "battery": "80% charge limit", "timeout": "Light timeout",
                      "effect": "RGB effects", "zones": "RGB zones", "fan": "Fan targets"}
            for control, widget in ((True, self.eligible), (False, self.observed)):
                lines = [f"{titles.get(k, k.capitalize())}   ·   {v.provider}"
                         for k, v in report.capabilities.items() if report.permits(k) == control]
                widget.set_text("\n".join(lines) or "None detected")
            details = state.report.extras
            url, title = details["guide"]
            self.advice.set_text(details["family"] + "  ·  " + details["advice"])
            if self.docs.get_uri() != url:
                self.docs.set_uri(url)
                self.docs.set_label(title + " ↗")
        driver = state.report.driver if state.report else "Linux"
        keys = "Four-zone RGB" if kb and kb.supported else "RGB unavailable"
        profiles = ", ".join(state.modes) or "No system profiles"
        self.info.set_text(f"{state.model}   ·   {driver}   ·   {keys}\n{profiles}   ·   {len(state.fans)} fan channels")
