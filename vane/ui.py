"""GTK 4 interface. Sensor polling never changes the user's pending command."""

from pathlib import Path
import time
import subprocess
from threading import Thread

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk, Pango

from . import hardware, terminal, config, fans, keyboard, session
from . import presets
from .trends import Trends, Resources
from .preset_ui import PresetPage
from .diagnostics import Diagnostics
from .adaptive import Adjustments, Telemetry
from .widgets import V, H, CENTER, box, label, space, button, toggle
from .monitor import Monitor, Snapshot
from .keyboard_ui import KeyboardPage
from .dashboard import Overview, HistoryPanel, SettingsPage, BatteryPage
from .art import ICE, INK, IRIS, MUTED, Rotor, Symbol

BASE = Path(__file__).parent
DESCRIPTIONS = {"Quiet": "Lower noise", "Balanced": "Everyday use", "Performance": "Heavy workloads"}

def percentage(value):
    return "Auto" if value == 0 else f"{value}%"


class FanCard(Gtk.Box):
    def __init__(self, fan, index, changed):
        super().__init__(orientation=V, spacing=12, hexpand=True)
        self.add_css_class("card")
        self.channel = fan.channel
        self.add_css_class("iris" if index % 2 else "ice")
        self.rotor = Rotor(IRIS if index % 2 else ICE)
        self.name = label(fan.name, "fan-name", hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        self.temp = label(style="temp")
        self.speed = label("—", "speed")
        self.status = label(style="muted")
        details = box(box(self.name, self.temp, gap=6),
                      box(self.speed, label("RPM", "rpm", valign=Gtk.Align.END), gap=9),
                      self.status, vertical=True, gap=2, valign=CENTER, hexpand=True)
        self.append(box(self.rotor, details, gap=22))
        if self.channel is not None:
            self.value = label(style="value")
            self.scale = Gtk.Scale.new_with_range(H, 0, 100, 1)
            self.scale.set_draw_value(False)
            self.scale.set_round_digits(0)
            self.scale.set_increments(1, 5)
            self.scale.set_tooltip_text("0 = automatic cooling • 1–100 = fixed fan percentage")
            self.scale.update_property([Gtk.AccessibleProperty.LABEL], [fan.name + " target"])
            self.scale.connect("value-changed", lambda s: changed(self.channel, int(s.get_value())))
            self.append(box(style="divider"))
            self.append(box(box(label("Target", "muted"), space(), self.value),
                            self.scale, vertical=True, gap=3))
        else:
            self.add_css_class("aux")

    def refresh(self, fan, state, draft, peak, unit):
        from .dashboard import temp, fmt
        self.speed.set_text("—" if fan.rpm is None else f"{fan.rpm:,}")
        self.temp.set_text(temp(fan.temperature, unit) if fan.temperature else "")
        level = None
        if fan.channel is not None:
            level = draft[fan.channel]
            self.scale.set_value(level)
            self.value.set_text(percentage(level) if level else "0% · Auto")
            applied = percentage(state.applied[fan.channel]) if state.applied else "Unknown"
            self.status.set_text(f"Set  {applied}")
        else:
            self.status.set_text("Monitor only")
        if fan.rpm is None:
            self.status.set_text("RPM unavailable")
        elif fan.rpm == 0:
            self.status.set_text("Stopped")
        self.rotor.update(level, bool(fan.rpm))
        if fan.channel is not None and not fan.rpm:
            self.status.set_text(f"Set  {applied}")
        self.status.set_text(self.status.get_text() + "   ·   Peak " + fmt(peak))


class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        self.config = config.load()
        super().__init__(application=app, title="Vane", default_width=self.config["width"],
                         default_height=self.config["height"])
        self.set_size_request(920, 550)
        self.add_css_class("vane")
        self.closed = self.busy = self.polling = self.updating = False
        from collections import deque
        self.errors = deque(maxlen=6)
        self.paused = self.exiting = False
        self.saved_target = None
        self.pending_refresh = self.reset_targets = False
        self.state = self.kb = self.signature = None
        self.cards = []
        self.copy_timer = self.notice_timer = self.timer = 0
        self.keyboard_at = 0
        self.monitor, self.snapshot = Monitor(), Snapshot()
        self.fans = fans.Draft(tuple(self.config["custom"]))
        self.installing = False
        self.session = session.Session(self.auth_changed)
        self.available = session.installed()
        self.build_header()
        self.notice = label(style="notice", wrap=True, visible=False)
        self.page_name = label("Overview", "page-title")
        self.power = label(style="power")
        self.overview = Overview(self, self.build_modes())
        self.cooling = self.build_fans()
        self.keys = KeyboardPage(self)
        self.battery = BatteryPage(self)
        self.telemetry = Telemetry(self)
        self.limits = Adjustments(self)
        self.led = Adjustments(self)
        self.keys.prepend(self.led)
        self.battery.append(self.limits)
        self.overview.append(self.telemetry)
        self.backend_note = label(style="muted", wrap=True)
        self.overview.append(self.backend_note)
        self.resources = Resources()
        self.overview.insert_child_after(self.resources, self.overview.get_first_child())
        self.settings = SettingsPage(self)
        self.diagnostics = Diagnostics(self)
        self.workflows = PresetPage(self)
        self.trends = Trends(self)
        self.stack = Gtk.Stack(hhomogeneous=False, vhomogeneous=False)
        self.nav = {}
        sidebar = box(style="sidebar", vertical=True, gap=6)
        for name, icon, page in (
                ("Overview", "view-grid-symbolic", self.overview),
                ("Cooling", "weather-windy-symbolic", self.cooling),
                ("History", "utilities-system-monitor-symbolic", self.trends),
                ("Presets", "starred-symbolic", self.workflows),
                ("Keyboard", "input-keyboard-symbolic", self.keys),
                ("Battery", "battery-good-symbolic", self.battery),
                ("Hardware", "computer-symbolic", self.settings.hardware),
                ("Diagnostics", "dialog-information-symbolic", self.diagnostics),
                ("Settings", "preferences-system-symbolic", self.settings)):
            item = button(box(Gtk.Image.new_from_icon_name(icon), label(name), gap=12),
                          lambda n=name: self.navigate(n), "nav")
            self.nav[name] = item
            sidebar.append(item)
            page.set_margin_bottom(16)
            viewport = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                           vexpand=True, hexpand=True, child=page)
            self.stack.add_named(viewport, name)
        sidebar.append(Gtk.Box(vexpand=True))
        self.auth_status = label(style="muted", wrap=True)
        self.auth_button = button(label("Unlock", halign=CENTER), self.authorize)
        sidebar.append(box(box(style="divider"), self.auth_status, self.auth_button,
                           gap=12, vertical=True))
        self.main = box(box(self.page_name, space(), self.power, gap=12), self.notice,
                        self.stack, gap=16, vertical=True, margin_top=20, margin_end=24,
                        margin_start=24, margin_bottom=6, hexpand=True)
        self.set_child(box(sidebar, self.main))
        self.stack.set_sensitive(False)
        self.navigate("Overview")
        self.auth_changed("")
        self.watch = session.DesktopWatch(self.lock, self.resume)
        self.scheme = None
        from gi.repository import Gio
        schema = Gio.SettingsSchemaSource.get_default().lookup("org.gnome.desktop.interface", True)
        if schema and schema.has_key("color-scheme"):
            self.scheme = Gio.Settings.new("org.gnome.desktop.interface")
            self.scheme_signal = self.scheme.connect("changed::color-scheme", self.theme)
        self.theme()
        if self.config["maximized"]:
            self.maximize()
        self.connect("close-request", self.on_close)
        self.initial = True
        self.schedule()
        self.poll()

    def theme(self, *_):
        choice = self.config["theme"]
        dark = self.scheme and self.scheme.get_string("color-scheme") == "prefer-dark"
        toggle(self, "light", choice == "Light" or (choice == "System" and not dark))
        self.history.refresh()

    def preference(self, key, value):
        self.config[key] = value
        if key == "interval":
            self.schedule()
        if key == "theme":
            self.theme()
        self.save_config()
        self.refresh()

    def save_config(self):
        try:
            config.save(self.config)
        except OSError:
            self.show_error("Unable to save local preferences.")

    def navigate(self, name):
        self.stack.set_visible_child_name(name)
        self.page_name.set_text(name)
        for title, item in self.nav.items():
            toggle(item, "chosen", title == name)
            item.update_state([Gtk.AccessibleState.PRESSED], [int(title == name)])
        if name == "History":
            self.trends.refresh()
        if name == "Cooling":
            self.history.refresh()
        if name in ("Keyboard", "Settings", "Battery", "Presets", "Diagnostics", "Hardware"):
            self.available = session.installed()
            self.manual_refresh()

    def setup(self):
        if session.ROOT == Path("/usr/share/vane"):
            self.show_error("Use the matching helper package. See the installation guide first.")
            return
        if self.installing or self.session.child or self.available:
            return
        action = "update" if session.HELPER.exists() or session.POLICY.exists() else "install"
        dialog = Gtk.MessageDialog(
            transient_for=self, modal=True, destroy_with_parent=True, text="Set up hardware controls?",
            secondary_text="Ubuntu will ask for administrator authentication to install these two "
            "root-owned files. No service will be installed.\n\n"
            "/usr/libexec/vane-helper (0755)\n"
            "/usr/share/polkit-1/actions/dev.vane.Vane.policy (0644)")
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button(action.capitalize(), Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def finish(ok):
            self.installing = False
            if not self.closed:
                self.available = session.installed()
                self.refresh()
                if ok and self.available:
                    self.show_error("Setup verified. Unlock to start a hardware session.", True)
                else:
                    self.show_error("Setup cancelled or incomplete. Run ./setup-helper.py verify in the project folder.")

        def install():
            try:
                status = subprocess.run([str(session.ROOT / "setup-helper.py"), action],
                                        cwd="/", stdin=subprocess.DEVNULL, timeout=300)
                ok = status.returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                ok = False
            GLib.idle_add(finish, ok)

        def answer(d, response):
            d.destroy()
            if response == Gtk.ResponseType.ACCEPT and not self.closed:
                self.installing = True
                self.refresh()
                Thread(target=install, daemon=True).start()
        dialog.connect("response", answer)
        dialog.present()

    def authorize(self):
        if self.session.child:
            self.lock()
        else:
            self.available = session.installed()
            if self.available:
                self.session.start()
            else:
                self.navigate("Settings")
                self.show_error("Set up the hardware helper below to unlock controls.")

    def lock(self):
        if self.session.child:
            self.session.close("Controls locked. Monitoring continues.")

    def resume(self):
        self.lock()
        self.monitor.resume()
        self.manual_refresh()

    def auth_changed(self, message):
        if self.closed:
            return
        unlocked = self.session.unlocked
        if not unlocked:
            self.saved_target = None
        title = "Controls unlocked" if unlocked else (
            "Authentication required" if self.session.child else "Controls locked")
        self.auth_status.set_text(title)
        toggle(self.auth_status, "accent", unlocked)
        self.auth_button.get_child().set_text("Lock controls" if unlocked else
                                              "Cancel" if self.session.child else "Unlock")
        self.show_error(message)
        self.refresh()

    @property
    def writable(self):
        return self.session.unlocked and not self.busy and not self.paused and not self.exiting and self.stack.get_sensitive()

    def build_header(self):
        header = Gtk.HeaderBar()
        header.set_title_widget(Gtk.Box())
        logo = Gtk.Image.new_from_file(str(BASE / "vane.svg"))
        logo.set_pixel_size(35)
        self.model = label("Detecting hardware…", "model", ellipsize=Pango.EllipsizeMode.END,
                           max_width_chars=32)
        header.pack_start(box(logo, label("Vane", "brand"), Gtk.Separator(orientation=V),
                              self.model, gap=7))
        self.live = label("Connecting…", "muted")
        refresh = button(Gtk.Image.new_from_icon_name("view-refresh-symbolic"), self.manual_refresh,
                         tip="Refresh hardware readings")
        self.pause = button(Gtk.Image.new_from_icon_name("media-playback-pause-symbolic"),
                            self.pause_monitor, tip="Pause monitoring and lock controls")
        header.pack_end(box(self.live, self.pause, refresh, gap=9))
        self.set_titlebar(header)

    def build_modes(self):
        self.mode_note = label(style="muted", ellipsize=Pango.EllipsizeMode.END)
        self.options = {}
        row = box(homogeneous=True, gap=12)
        for mode, description in DESCRIPTIONS.items():
            icon = Symbol(mode, 24)
            txt = box(label(mode, "mode-title"), label(description, "muted"),
                      vertical=True, gap=2, hexpand=True)
            radio = box(style="radio", valign=CENTER)
            choice = button(box(icon, txt, radio, gap=14),
                            lambda name=mode: self.select_mode(name), "mode")
            self.options[mode] = (choice, icon)
            row.append(choice)
        head = box(label("System profile", "heading"), self.mode_note, space(), gap=12)
        return box(head, row, vertical=True, gap=12)

    def build_fans(self):
        self.count = label(style="muted")
        self.fan_active = label(style="accent")
        self.presets = {}
        self.toolbar = box(style="presets", valign=CENTER)
        for name in hardware.FAN_MODES:
            item = button(label(name), lambda n=name: self.prepare(n), "preset")
            self.presets[name] = item
            self.toolbar.append(item)
        head = box(self.fan_active, self.count, space(), self.toolbar, gap=14)
        self.grid = Gtk.Grid(column_spacing=14, row_spacing=12, column_homogeneous=True)
        self.empty = label("Looking for fan sensors…", "muted", wrap=True)
        self.apply = button(label("Apply", halign=CENTER), self.apply_fans, "primary")
        self.apply.set_size_request(104, -1)
        self.explain = label(style="muted", wrap=True, hexpand=True)
        self.history = HistoryPanel(self)
        return box(head, self.grid, self.empty, box(self.explain, self.apply, gap=16),
                   box(style="divider"), self.history, gap=16, vertical=True)

    def build_console(self):
        self.copy_text = label("Copy command")
        self.copy_icon = Symbol("copy", 16)
        self.copy_btn = button(box(self.copy_icon, self.copy_text, gap=7), self.copy)
        self.run_btn = button(box(Symbol("terminal", 18, INK), label("Run in terminal"), gap=8),
                              self.run, "primary", "Open a terminal and wait for Enter")
        self.command = label(style="command", selectable=True, wrap=True, hexpand=True,
                             wrap_mode=Pango.WrapMode.CHAR)
        self.hint = label("Press Enter in the terminal to apply.", "muted", wrap=True, hexpand=True)
        self.preview = label("Preview only", "muted")
        heading = box(label("Fan command", "console-title"), space(), self.preview, gap=10)
        code = box(label("$", "accent", valign=Gtk.Align.START), self.command, gap=10, style="code")
        actions = box(Symbol("info", 16), self.hint, self.copy_btn, self.run_btn, gap=10)
        self.console = box(heading, code, actions, vertical=True, gap=13, style="console")
        self.unavailable = label(style="muted", wrap=True)
        return box(self.console, self.unavailable, vertical=True)

    def schedule(self):
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add_seconds(self.config["interval"], self.poll)

    def pause_monitor(self):
        if self.busy:
            return
        self.paused = not self.paused
        self.pause.get_child().set_from_icon_name(
            "media-playback-start-symbolic" if self.paused else "media-playback-pause-symbolic")
        self.pause.set_tooltip_text("Resume monitoring" if self.paused else "Pause monitoring and lock controls")
        if self.paused:
            self.lock()
            self.live.set_text("Paused")
            self.stack.set_sensitive(False)
        else:
            self.monitor.resume()
            self.manual_refresh()
        self.refresh()

    def manual_refresh(self):
        self.keyboard_at = 0
        if self.polling:
            self.pending_refresh = True
        else:
            self.poll()

    def poll(self):
        if self.closed:
            return False
        if not self.polling and not self.busy and not self.paused and not self.exiting:
            self.polling = True
            kb = self.kb if time.monotonic() - self.keyboard_at < 30 else None
            if kb is None:
                self.keyboard_at = time.monotonic()
            Thread(target=self.read_hardware, args=(kb,), daemon=True).start()
        return True

    def read_hardware(self, kb):
        try:
            state = hardware.inspect_system()
            snap = self.monitor.sample(state)
            keys = kb or keyboard.read_keyboard()
            if state.report:
                from dataclasses import replace
                allow = state.report.permits
                keys = replace(keys, verified=keys.verified and (allow("zones") or allow("effect")),
                               zones_available=keys.zones_available and allow("zones"),
                               effects_available=keys.effects_available and allow("effect"),
                               timeout=keys.timeout if allow("timeout") else None)
        except Exception as exc:
            GLib.idle_add(self.receive, None, str(exc))
        else:
            GLib.idle_add(self.receive, state, "", snap, keys)

    def receive(self, state, error, snap=None, keys=None):
        self.polling = False
        if self.closed or self.busy or self.paused or self.exiting:
            return False
        if self.pending_refresh:
            self.pending_refresh = False
            self.poll()
            return False
        self.stack.set_sensitive(not error)
        if error:
            self.live.set_text("Offline")
            toggle(self.live, "live", False)
            self.show_error(error)
            return False
        self.live.set_text("●  Live")
        toggle(self.live, "live", True)
        self.model.set_text(state.model)
        self.model.set_tooltip_text(state.model)
        previous = self.state
        if previous and not self.reset_targets and (state.current != previous.current or
                                                   state.applied != previous.applied):
            self.show_error("Profile or cooling changed outside Vane. Review the current settings.")
        self.state = state
        if not presets.restorable(self.saved_target, state):
            self.saved_target = None
        if self.session.generation == "legacy" and self.session.child and not session.installed():
            self.session.close("Hardware configuration changed. Controls locked.")
        self.snapshot = snap or self.snapshot
        self.kb = keys or self.kb
        self.fans.observe(state.applied, self.reset_targets)
        if self.fans.editing == "Custom" and state.applied is not None:
            self.config["custom"] = list(self.fans.custom)
        self.reset_targets = False
        signature = tuple((fan.name, fan.channel) for fan in state.fans)
        if signature != self.signature:
            self.signature = signature
            for card in self.cards:
                self.grid.remove(card)
            self.cards = []
            for index, fan in enumerate(state.fans):
                card = FanCard(fan, index, self.changed)
                self.grid.attach(card, index % 2, index // 2, 2 if len(state.fans) == 1 else 1, 1)
                self.cards.append(card)
        self.refresh()
        if self.initial:
            self.initial = False
            if self.config["startup"] and self.available and self.can_control():
                self.session.start()
        return False

    def can_control(self):
        report = self.state.report
        return not report or any(report.permits(key) for key in report.capabilities)

    def refresh(self):
        if not self.state or self.closed:
            return
        state = self.state
        ac = {True: "AC power", False: "On battery", None: "Power unknown"}[state.ac]
        b = self.snapshot.battery
        self.power.set_text(f"{ac}   ·   {b.percent}%" if b and b.percent is not None else ac)
        self.render_modes()
        self.overview.refresh(state, self.snapshot, fans.mode(state.applied), self.config["unit"])
        self.keys.refresh(self.kb, self.writable)
        self.battery.refresh(state, self.snapshot, self.writable)
        self.telemetry.refresh(self.snapshot)
        controls = state.report.extras.get("controls", ()) if state.report else ()
        self.led.refresh(tuple(c for c in controls if c.op == "brightness"), self.writable)
        self.limits.refresh(tuple(c for c in controls if c.op != "brightness"), self.writable)
        if any(c.op == "brightness" for c in controls):
            self.keys.message.set_visible(False)
        self.auth_button.set_visible(bool(self.session.child) or self.can_control())
        if not self.session.child:
            self.auth_status.set_text("Controls locked" if self.can_control() else "Monitoring only")
        self.pause.set_sensitive(not self.busy and not self.exiting)
        self.auth_button.set_sensitive(not self.installing and not self.paused and not self.exiting)
        if state.report:
            driver = state.report.driver
            status = "Controller ready" if state.controller else "Standard interfaces"
            self.backend_note.set_text(f"{driver}   ·   {status}   ·   {self.auth_status.get_text()}")
        self.resources.refresh(self.snapshot)
        self.workflows.refresh()
        self.diagnostics.refresh()
        if self.stack.get_visible_child_name() == "History":
            self.trends.refresh()
        self.settings.refresh(state, self.kb)
        if self.stack.get_visible_child_name() == "Cooling":
            self.history.refresh()
        running = sum(bool(fan.rpm) for fan in state.fans)
        known = sum(fan.rpm is not None for fan in state.fans)
        status = f"{running} of {len(state.fans)} running" if known == len(state.fans) else (
            f"{running} running · {len(state.fans) - known} unavailable")
        self.count.set_text(status if state.fans else "")
        self.empty.set_visible(not state.fans)
        self.empty.set_text("No fan RPM sensors were reported by Linux.")
        self.grid.set_visible(bool(state.fans))
        supported = state.controller is not None and state.applied is not None
        self.toolbar.set_visible(supported)
        self.apply.set_visible(supported)
        self.console.set_visible(supported)
        self.unavailable.set_visible(not supported)
        self.unavailable.set_text("No readable Linuwu-Sense fan_speed interface. Monitoring only.")
        self.render_draft()

    def render_modes(self):
        state = self.state
        note = ""
        if self.busy:
            note = "Checking driver…"
        elif not state.modes:
            note = "No supported profiles detected"
        elif state.acer and state.ac is not True:
            note = "Quiet and Performance require AC power"
        elif not state.selected:
            note = "Other profile active" if state.current else "Profile unknown"
        elif not self.session.unlocked:
            note = "Unlock to change"
        self.mode_note.set_text(note)
        for name, (widget, icon) in self.options.items():
            widget.set_visible(name in state.modes)
            reason = state.blocked(name)
            chosen = state.selected == name
            widget.set_sensitive(not reason and self.writable)
            toggle(widget, "chosen", chosen)
            icon.tint(ICE if chosen else MUTED)
            widget.update_state([Gtk.AccessibleState.PRESSED], [int(chosen)])
            tip = f"Switch system profile to {state.modes.get(name, name)}"
            if state.acer and name == "Quiet":
                tip += " • The driver also restores automatic fan control"
            widget.set_tooltip_text(reason or tip)

    def select_mode(self, name):
        if not self.writable or self.state.blocked(name) or name == self.state.selected:
            return
        self.submit(hardware.profile_request(self.state, name), name + " profile confirmed.")

    def submit(self, request, message):
        if not self.writable:
            return
        self.busy = True
        self.show_error("")
        self.refresh()

        def done(status, error):
            if self.closed:
                return
            self.busy = False
            if request["op"] in ("fan", "profile"):
                self.reset_targets = True
            if status == "confirmed":
                self.remember(request)
            if status == "submitted":
                text = "Lighting submitted. Hardware readback unavailable."
            else:
                text = error or message
            self.show_error(text, not error)
            self.manual_refresh()

        self.session.request(request, done)

    def show_error(self, message, success=False):
        if self.notice_timer:
            GLib.source_remove(self.notice_timer)
            self.notice_timer = 0
        if message and not success:
            self.errors.append(message[:240])
        self.notice.set_text(message)
        toggle(self.notice, "success", success)
        self.notice.set_visible(bool(message))
        if message:
            def clear():
                self.notice_timer = 0
                self.notice.set_visible(False)
                return False
            self.notice_timer = GLib.timeout_add_seconds(5 if success else 12, clear)

    def prepare(self, name):
        if self.state and self.state.applied is not None:
            self.fans.choose(name)
            self.navigate("Cooling")
            self.render_draft()

    def changed(self, channel, value):
        if not self.updating and self.fans.editing == "Custom":
            self.fans.adjust(channel, value)
            self.config["custom"] = list(self.fans.custom)
            self.render_draft()

    def apply_fans(self):
        if not self.writable or self.fans.current is None:
            return
        pair = self.fans.targets
        if self.fans.low:
            dialog = Gtk.MessageDialog(
                transient_for=self, modal=True, destroy_with_parent=True,
                message_type=Gtk.MessageType.WARNING, text="Apply low fixed fan speed?",
                secondary_text=f"CPU {percentage(pair[0])}  ·  GPU {percentage(pair[1])}\n"
                "A fixed speed below 40% may provide too little cooling under load. "
                "Monitor temperatures and return to Automatic if needed.")
            dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
            dialog.add_button("Apply low speed", Gtk.ResponseType.ACCEPT)
            dialog.set_default_response(Gtk.ResponseType.CANCEL)

            def answer(d, response):
                d.destroy()
                if (response == Gtk.ResponseType.ACCEPT and self.writable
                        and self.fans.current is not None and pair == self.fans.targets):
                    self.submit(self.fans.request(True), "Fan settings confirmed.")
            dialog.connect("response", answer)
            dialog.present()
        else:
            self.submit(self.fans.request(), "Fan settings confirmed.")

    def render_draft(self):
        state, draft = self.state, self.fans
        self.updating = True
        try:
            for i, (card, fan) in enumerate(zip(self.cards, state.fans)):
                peaks = self.snapshot.fan_peak
                card.refresh(fan, state, draft.targets, peaks[i] if i < len(peaks) else None,
                             self.config["unit"])
                if fan.channel is not None:
                    card.scale.set_sensitive(draft.editing == "Custom" and not self.busy)
        finally:
            self.updating = False
        self.fan_active.set_text("Driver target   ·   " + fans.mode(state.applied))
        if not state.controller or state.applied is None:
            self.explain.set_text(self.unavailable.get_text())
            return
        self.toolbar.set_sensitive(not self.busy)
        for name, item in self.presets.items():
            chosen = draft.editing == name
            toggle(item, "chosen", chosen)
            item.update_state([Gtk.AccessibleState.PRESSED], [int(chosen)])
        self.apply.set_sensitive(self.writable and draft.targets != state.applied)
        toggle(self.explain, "warning", draft.low)
        text = {"High": "Maximum cooling at 100% increases fan noise.",
                "Automatic": "The firmware adjusts both fans. 0% means automatic, not stopped.",
                "Custom": "Set each target separately. 0% returns that fan to automatic control."}[draft.editing]
        if draft.low:
            text = "A fixed speed below 40% may provide insufficient cooling. 0% means automatic."
        self.explain.set_text(text + ("" if self.session.unlocked else " Unlock to apply."))
        command = hardware.fan_command(state.controller, draft.targets)
        if command != self.command.get_text():
            self.command.set_text(command)
            self.reset_copy()
        self.hint.set_text("Low fixed speed. Check temperatures." if draft.low else
                           "Press Enter in the terminal to apply.")
        toggle(self.hint, "warning", draft.low)
        self.preview.set_text("Cooling page targets  ·  Manual fallback")

    def reset_copy(self):
        if self.copy_timer:
            GLib.source_remove(self.copy_timer)
            self.copy_timer = 0
        self.copy_text.set_text("Copy command")
        self.copy_icon.name = "copy"
        self.copy_icon.render()
        return False

    def check_fallback(self):
        try:
            current = hardware.inspect_system()
            if (current.controller and current.applied is not None
                    and current.controller == self.state.controller
                    and self.command.get_text() == hardware.fan_command(current.controller, self.fans.targets)):
                return True
        except (OSError, ValueError, RuntimeError):
            pass
        self.show_error("Controller changed. Refresh before preparing a command.")
        return False

    def copy(self):
        if not self.check_fallback():
            return
        self.get_clipboard().set(self.command.get_text())
        self.reset_copy()
        self.copy_text.set_text("Copied")
        self.copy_icon.name = "check"
        self.copy_icon.render()
        self.copy_timer = GLib.timeout_add(1800, self.reset_copy)

    def run(self):
        if not self.check_fallback():
            return
        self.show_error("")
        try:
            process = terminal.open_terminal(self.state.controller, self.fans.targets)
        except (RuntimeError, OSError) as exc:
            self.show_error(str(exc))
            return

        def check():
            if process.wait() != 0:
                GLib.idle_add(self.show_error, "Terminal closed or cancelled. You can copy the command.")
        Thread(target=check, daemon=True).start()

    def remember(self, request):
        if request["op"] == "fan":
            pair = request["cpu"], request["gpu"]
            self.saved_target = (self.state.controller, self.state.ac, pair) if any(pair) else None
        if request["op"] == "profile":
            self.saved_target = None

    def on_close(self, *_):
        if self.exiting:
            return True
        if (self.config["restore"] and self.writable and self.session.child
                and presets.restorable(self.saved_target, self.state)):
            self.exiting = True
            self.stack.set_sensitive(False)
            self.refresh()
            self.show_error("Checking whether automatic cooling can be restored…", True)
            child = self.session.child

            def check():
                try:
                    current = hardware.inspect_system()
                except (OSError, ValueError, RuntimeError):
                    current = None
                GLib.idle_add(self.restore, child, current)
            Thread(target=check, daemon=True).start()
            return True
        self.shutdown()
        return False

    def restore(self, child, current):
        def finish(status, error):
            self.saved_target = None
            self.exiting = False
            if status == "confirmed":
                GLib.idle_add(self.close)
            else:
                self.stack.set_sensitive(True)
                self.show_error("Automatic cooling unconfirmed. " + (error or "Check current targets."))
                self.refresh()
                self.manual_refresh()

        if (self.session.child is not child or not self.session.unlocked
                or not presets.restorable(self.saved_target, current)):
            finish("", "Session or hardware changed. Close again to leave settings unchanged.")
            return
        if self.session.generation == "current":
            cpu, gpu = current.applied
            request = dict(op="restore", cpu=cpu, gpu=gpu, ac=current.ac)
        else:
            request = dict(op="fan", cpu=0, gpu=0, confirmed=False)
        self.session.request(request, finish)

    def shutdown(self):
        self.closed = True
        self.session.close()
        self.watch.stop()
        if self.scheme:
            self.scheme.disconnect(self.scheme_signal)
        for timer in (self.timer, self.notice_timer):
            if timer:
                GLib.source_remove(timer)
        self.reset_copy()
        self.config["maximized"] = self.is_maximized()
        if not self.is_maximized():
            self.config["width"], self.config["height"] = self.get_default_size()
        self.save_config()
        return False

class Vane(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="dev.vane.Vane")

    def do_activate(self):
        if not self.get_active_window():
            css = Gtk.CssProvider()
            css.load_from_path(str(BASE / "theme.css"))
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                      Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            self.window = Window(self)
        self.get_active_window().present()
