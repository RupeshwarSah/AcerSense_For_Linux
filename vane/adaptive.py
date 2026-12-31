"""Native disclosure rows for optional sensors and driver-advertised settings."""

import re

from .widgets import CENTER, Gtk, H, V, box, button, label
from gi.repository import Pango


def _text(widget, value):
    # Preserve selection if a background sample has not changed the text.
    if widget.get_text() != value:
        widget.set_text(value)


def _reading(value="", style="power"):
    return label(value, style, selectable=True, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                 hexpand=True, max_width_chars=70)


def _battery_summary(battery):
    from .dashboard import fmt
    b = battery
    unit = " " + b.unit
    p = int(b.unit == "Wh")
    eta = f"{b.minutes // 60} h {b.minutes % 60} min" if b.minutes else "—"
    return (
        f"Health  {fmt(b.health, '%', 1)}    ·    Cycles  {fmt(b.cycles)}    ·    "
        f"Power  {fmt(b.watts, ' W', 1)}    ·    Estimated time  {eta}\n"
        f"Current  {fmt(b.now, unit, p)}    ·    Full  {fmt(b.full, unit, p)}    ·    "
        f"Design  {fmt(b.design, unit, p)}"
    )


class Telemetry(Gtk.Box):
    """Expandable processor and graphics data, plus every secondary battery."""

    def __init__(self, window):
        super().__init__(orientation=V, spacing=10, visible=False)
        self.window = window
        self.details = Gtk.Expander(label="Sensor details")
        self.lines = box(vertical=True, gap=9, style="card", margin_top=9)
        self.labels = []
        self.details.set_child(self.lines)
        self.append(self.details)
        self.packs = []

    def refresh(self, snap):
        lines = getattr(snap, "details", ())
        secondary = getattr(snap, "batteries", ())[1:]
        self.set_visible(bool(lines or secondary))
        self.details.set_visible(bool(lines))
        while len(self.labels) > len(lines):
            self.lines.remove(self.labels.pop())
        while len(self.labels) < len(lines):
            self.labels.append(_reading())
            self.lines.append(self.labels[-1])
        for widget, line in zip(self.labels, lines):
            if self.window.config["unit"] == "°F":
                line = re.sub(r"(-?\d+(?:\.\d+)?)\s*°C",
                              lambda m: f"{float(m[1]) * 1.8 + 32:.0f} °F", line)
            _text(widget, line)

        while len(self.packs) > len(secondary):
            self.remove(self.packs.pop()[0])
        while len(self.packs) < len(secondary):
            expander = Gtk.Expander()
            title = label(style="power", ellipsize=Pango.EllipsizeMode.END,
                          hexpand=True, max_width_chars=48)
            amount = label(style="accent")
            expander.set_label_widget(box(title, amount, gap=12, hexpand=True))
            body = _reading(style="muted")
            bar = Gtk.ProgressBar()
            expander.set_child(box(bar, body, vertical=True, gap=10, style="card", margin_top=8))
            self.packs.append((expander, title, amount, bar, body))
            self.append(expander)
        for i, ((_, title, amount, bar, body), bat) in enumerate(zip(self.packs, secondary), 2):
            _text(title, f"Battery {i}    ·    {bat.name or 'Secondary'}")
            charge = "—" if bat.percent is None else f"{bat.percent}%"
            _text(amount, f"{bat.status}    ·    {charge}")
            bar.set_visible(bat.percent is not None)
            bar.set_fraction((bat.percent or 0) / 100)
            _text(body, _battery_summary(bat))


def _display(op, value):
    if op in ("start", "end"):
        return f"{value}%"
    if op == "brightness" and value == 0:
        return "Off"
    return str(value).replace("_", " ")


class _Setting(Gtk.Box):
    """The selection is an index into the exact choices from this discovery."""

    def __init__(self, window, control):
        super().__init__(spacing=14)
        self.window = window
        self.control = control
        self.writable = False
        self.add_css_class("card")
        current = _display(control.op, control.value)
        self.append(box(label(control.title.removesuffix(" (%)"), "fan-name", wrap=True),
                        label(f"Current   ·   {current}", "muted"), vertical=True,
                        gap=4, hexpand=True, valign=CENTER))
        self.initial = control.choices.index(control.value)
        self.apply = button(label("Apply"), self.submit, "primary")
        self.apply.update_property([Gtk.AccessibleProperty.LABEL], ["Apply " + control.title])
        self.scale = len(control.choices) > 12 and all(type(n) is int for n in control.choices)
        if self.scale:
            self.input = Gtk.Scale.new_with_range(H, 0, len(control.choices) - 1, 1)
            self.input.set_round_digits(0)
            self.input.set_size_request(150, -1)
            self.input.set_value(self.initial)
            self.value = label(style="accent", width_chars=5)
            self.append(self.input)
            self.append(self.value)
            self.input.connect("value-changed", self.sync)
        else:
            choices = [_display(control.op, v) for v in control.choices]
            self.input = Gtk.DropDown.new_from_strings(choices)
            self.input.set_selected(self.initial)
            self.append(self.input)
            self.input.connect("notify::selected", self.sync)
        self.input.set_valign(CENTER)
        self.input.update_property([Gtk.AccessibleProperty.LABEL], [control.title])
        self.append(self.apply)
        self.sync()

    @property
    def selected(self):
        index = round(self.input.get_value()) if self.scale else self.input.get_selected()
        if 0 <= index < len(self.control.choices):
            return self.control.choices[index]
        return None

    def sync(self, *_):
        choice = self.selected
        if self.scale:
            text = _display(self.control.op, choice)
            _text(self.value, text)
            self.input.update_property([Gtk.AccessibleProperty.VALUE_TEXT], [text])
        self.input.set_sensitive(self.writable)
        self.apply.set_sensitive(self.writable and choice is not None and choice != self.control.value)

    def submit(self):
        if self.writable and self.apply.get_sensitive() and self.get_parent() is not None:
            self.window.submit(self.control.request(self.selected), f"{self.control.title} updated.")


class Adjustments(Gtk.Box):
    """Keep a draft across polls only while all its capability evidence is unchanged."""

    def __init__(self, window):
        super().__init__(orientation=V, spacing=10, visible=False)
        self.window = window
        self.controls = ()
        self.rows = []

    def refresh(self, controls, writable):
        controls = tuple(c for c in controls if len(c.choices) > 1 and c.value in c.choices)
        if controls != self.controls:
            self.controls = controls
            for item in self.rows:
                item.writable = False
                self.remove(item)
            self.rows = [_Setting(self.window, c) for c in controls]
            for item in self.rows:
                self.append(item)
        self.set_visible(bool(controls))
        for item in self.rows:
            item.writable = writable
            item.sync()
