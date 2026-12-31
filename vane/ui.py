"""GTK 4 interface. Sensor polling never changes the user's pending command."""

from pathlib import Path
from threading import Thread

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk, Pango

from . import hardware, terminal
from .art import ICE, INK, IRIS, MUTED, Rotor, Symbol

BASE = Path(__file__).parent
V = Gtk.Orientation.VERTICAL
H = Gtk.Orientation.HORIZONTAL
CENTER = Gtk.Align.CENTER
DESCRIPTIONS = {"Quiet": "Lower noise", "Balanced": "Everyday use", "Performance": "Heavy workloads"}


def box(*children, gap=0, vertical=False, style=None, **kw):
    widget = Gtk.Box(orientation=V if vertical else H, spacing=gap, **kw)
    if style:
        widget.add_css_class(style)
    for child in children:
        widget.append(child)
    return widget


def label(text="", style=None, **kw):
    widget = Gtk.Label(label=text, xalign=0, **kw)
    if style:
        widget.add_css_class(style)
    return widget


def space():
    return Gtk.Box(hexpand=True)


def button(child, action, style=None, tip=None):
    widget = Gtk.Button(child=child, valign=CENTER)
    if style:
        widget.add_css_class(style)
    if tip:
        widget.set_tooltip_text(tip)
    widget.connect("clicked", lambda _: action())
    return widget


def toggle(widget, style, enabled):
    if enabled:
        widget.add_css_class(style)
    else:
        widget.remove_css_class(style)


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

    def refresh(self, fan, state, draft):
        self.speed.set_text("—" if fan.rpm is None else f"{fan.rpm:,}")
        self.temp.set_text(f"{fan.temperature} °C" if fan.temperature else "")
        level = None
        if fan.channel is not None:
            level = draft[fan.channel]
            self.scale.set_value(level)
            self.value.set_text(percentage(level) if level else "0% · Auto")
            applied = percentage(state.applied[fan.channel]) if state.applied else "Unknown"
            self.status.set_text(f"Current setting  ·  {applied}")
        else:
            self.status.set_text("Monitor only")
        if fan.rpm is None:
            self.status.set_text("RPM unavailable")
        elif fan.rpm == 0:
            self.status.set_text("Stopped")
        self.rotor.update(level, bool(fan.rpm))


class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Vane", default_width=890, default_height=690)
        self.add_css_class("vane")
        self.set_size_request(640, 460)
        self.state = None
        self.draft = [0, 0]
        self.dirty = self.updating = self.polling = self.switching = self.closed = False
        self.cards = []
        self.signature = None
        self.copy_timer = 0
        self.build_header()
        self.notice = label(style="notice", wrap=True, visible=False)
        self.content = box(self.notice, self.build_modes(), self.build_fans(),
                           self.build_console(), gap=22, vertical=True,
                           margin_top=20, margin_bottom=22, margin_start=28, margin_end=28)
        outer = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.content)
        self.set_child(outer)
        self.content.set_sensitive(False)
        self.connect("close-request", self.on_close)
        self.timer = GLib.timeout_add_seconds(2, self.poll)
        self.poll()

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
        refresh = button(Gtk.Image.new_from_icon_name("view-refresh-symbolic"), self.poll,
                         tip="Refresh hardware readings")
        header.pack_end(box(self.live, refresh, gap=9))
        self.set_titlebar(header)

    def build_modes(self):
        self.mode_note = label(style="muted", ellipsize=Pango.EllipsizeMode.END)
        self.power = label(style="power")
        self.plug = Symbol("plug", 16)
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
        head = box(label("System mode", "heading"), self.mode_note, space(),
                   box(self.plug, self.power, gap=6), gap=12)
        return box(head, row, vertical=True, gap=12)

    def build_fans(self):
        self.count = label(style="muted")
        self.presets = {}
        self.toolbar = box(style="presets", valign=CENTER)
        for name, value in hardware.PRESETS.items():
            tip = "Restore firmware control" if not value else f"Set both targets to {value}%"
            item = button(label(name), lambda n=value: self.set_targets(n), "preset", tip)
            self.presets[name] = item
            self.toolbar.append(item)
        head = box(label("Fan control", "heading"), self.count, space(), self.toolbar, gap=12)
        self.grid = Gtk.Grid(column_spacing=14, row_spacing=12, column_homogeneous=True)
        self.empty = label("Looking for fan sensors…", "muted", wrap=True)
        return box(head, self.grid, self.empty, gap=12, vertical=True)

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

    def poll(self):
        if self.closed:
            return False
        if not self.polling and not self.switching:
            self.polling = True
            Thread(target=self.read_hardware, daemon=True).start()
        return True

    def read_hardware(self):
        try:
            state = hardware.inspect_system()
        except Exception as exc:
            GLib.idle_add(self.receive, None, str(exc))
        else:
            GLib.idle_add(self.receive, state, "")

    def receive(self, state, error):
        self.polling = False
        if self.closed or self.switching:
            return False
        if error:
            self.live.set_text("Offline")
            toggle(self.live, "live", False)
            self.show_error(error)
            self.content.set_sensitive(False)
            return False
        self.content.set_sensitive(True)
        if self.live.get_text() == "Offline":
            self.show_error("")
        self.live.set_text("●  Live")
        toggle(self.live, "live", True)
        self.model.set_text(state.model)
        self.model.set_tooltip_text(state.model)
        if not self.state or state.controller != self.state.controller:
            self.dirty = False
        self.state = state
        self.render_modes()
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
        running = sum(bool(fan.rpm) for fan in state.fans)
        known = sum(fan.rpm is not None for fan in state.fans)
        status = f"{running} of {len(state.fans)} running" if known == len(state.fans) else (
            f"{running} running · {len(state.fans) - known} unavailable")
        self.count.set_text(status if state.fans else "")
        self.empty.set_visible(not state.fans)
        self.empty.set_text("No fan RPM sensors were reported by Linux.")
        self.grid.set_visible(bool(state.fans))
        self.toolbar.set_visible(bool(state.controller))
        self.console.set_visible(bool(state.controller))
        self.unavailable.set_visible(not state.controller)
        self.unavailable.set_text("Manual fan control needs a compatible Linuwu-Sense fan_speed interface. "
                                  "Available sensors are shown in monitor-only mode.")
        if state.applied == tuple(self.draft):
            self.dirty = False
        if not self.dirty:
            self.draft[:] = state.applied or (0, 0)
        self.render_draft()
        return False

    def render_modes(self):
        state = self.state
        self.power.set_text({True: "AC power", False: "On battery", None: ""}[state.ac])
        self.plug.set_visible(state.ac is True)
        note = ""
        if self.switching:
            note = "Waiting for confirmation…"
        elif not state.modes:
            note = "No supported profiles detected"
        elif state.acer and state.ac is False:
            note = "Quiet and Performance require AC power"
        elif not state.selected:
            note = "Other profile active" if state.current else "Profile unknown"
        self.mode_note.set_text(note)
        for name, (widget, icon) in self.options.items():
            reason = state.blocked(name)
            chosen = state.selected == name
            widget.set_sensitive(not reason and not self.switching)
            toggle(widget, "chosen", chosen)
            icon.tint(ICE if chosen else MUTED)
            widget.update_state([Gtk.AccessibleState.PRESSED], [int(chosen)])
            tip = f"Switch system profile to {state.modes.get(name, name)}"
            if state.acer and name == "Quiet":
                tip += " • The driver also restores automatic fan control"
            widget.set_tooltip_text(reason or tip)

    def select_mode(self, name):
        if self.switching or self.state.blocked(name) or name == self.state.selected:
            return
        self.show_error("")
        self.switching = True
        self.render_modes()

        def apply():
            try:
                hardware.switch_mode(name)
            except (OSError, RuntimeError) as exc:
                GLib.idle_add(self.mode_done, str(exc))
            else:
                GLib.idle_add(self.mode_done, "")
        Thread(target=apply, daemon=True).start()

    def mode_done(self, error):
        if not self.closed:
            self.switching = False
            self.show_error(error)
            self.render_modes()
            self.poll()
        return False

    def show_error(self, message):
        self.notice.set_text(message)
        self.notice.set_visible(bool(message))

    def changed(self, channel, value):
        if not self.updating:
            self.draft[channel] = value
            self.dirty = True
            self.render_draft()

    def set_targets(self, value):
        self.draft[:] = [value, value]
        self.dirty = True
        self.render_draft()

    def render_draft(self):
        self.updating = True
        try:
            for card, fan in zip(self.cards, self.state.fans):
                card.refresh(fan, self.state, self.draft)
        finally:
            self.updating = False
        if not self.state.controller:
            return
        for name, widget in self.presets.items():
            chosen = self.draft == [hardware.PRESETS[name]] * 2
            toggle(widget, "chosen", chosen)
            widget.update_state([Gtk.AccessibleState.PRESSED], [int(chosen)])
        command = hardware.fan_command(self.state.controller, self.draft)
        if command != self.command.get_text():
            self.command.set_text(command)
            self.reset_copy()
        low = any(0 < n < 40 for n in self.draft)
        toggle(self.hint, "warning", low)
        self.hint.set_text("Low fixed speed. Watch temperatures under load." if low else
                           "Press Enter in the terminal to apply.")
        self.preview.set_text("Preview only" if not low else "Press Enter in the terminal to apply")

    def reset_copy(self):
        if self.copy_timer:
            GLib.source_remove(self.copy_timer)
            self.copy_timer = 0
        self.copy_text.set_text("Copy command")
        self.copy_icon.name = "copy"
        self.copy_icon.render()
        return False

    def copy(self):
        self.get_clipboard().set(self.command.get_text())
        self.reset_copy()
        self.copy_text.set_text("Copied")
        self.copy_icon.name = "check"
        self.copy_icon.render()
        self.copy_timer = GLib.timeout_add(1800, self.reset_copy)

    def run(self):
        self.show_error("")
        try:
            process = terminal.open_terminal(self.state.controller, tuple(self.draft))
        except (RuntimeError, OSError) as exc:
            self.show_error(str(exc))
            return

        def check():
            if process.wait() != 0:
                GLib.idle_add(self.show_error, "Terminal closed or cancelled. You can copy the command.")
        Thread(target=check, daemon=True).start()

    def on_close(self, *_):
        self.closed = True
        GLib.source_remove(self.timer)
        self.reset_copy()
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
