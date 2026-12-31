"""Keyboard editor. Every adjustment is local until an Apply button is pressed."""

import sys

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, GLib, Graphene, Gtk

from .keyboard import (EFFECTS, MAX_PRESETS, SWATCHES, KeyboardState,
                       clean_presets, hex_color, valid_preset)


def describe(widget, name):
    widget.update_property([Gtk.AccessibleProperty.LABEL], [name])
    return widget


def rgba(color):
    value = Gdk.RGBA()
    value.parse("#" + color)
    return value


class KeyGroup(Gtk.Widget):
    """Resizable banks of keys. GTK draws directly into the window's snapshot."""

    ROWS = (
        ((1, 1, 1, 1), (1, 1, 1, 1), (1, 1, 1, 1), (1, 1, 1, 1)),
        ((1, 1, 1, 1), (1, 1, 1, 1), (1, 1, 1, 2), (1, 1, 1, 1)),
        ((1.5, 1, 1, 1), (1, 1, 1, 1), (1, 1, 1, 1.5), (1, 1, 1, 1)),
        ((1.8, 1, 1, 1), (1, 1, 1, 1), (1, 1, 2.2), (1, 1, 1, 1)),
        ((2, 1, 1), (1, 1, 1, 1), (1, 1, 2), (1, 1, 1, 1)),
        ((1.2, 1, 1, 1), (4,), (1, 1, 1, 1), (2, 1, 1)),
    )

    def __init__(self, index):
        super().__init__(hexpand=True)
        self.index = index
        self.color = None
        self.level = 0

    def do_measure(self, orientation, _for_size):
        return (76, 120, -1, -1) if orientation == Gtk.Orientation.HORIZONTAL else (80, 80, -1, -1)

    def paint(self, color, level):
        if (self.color, self.level) != (color, level):
            self.color, self.level = color, level
            self.queue_draw()

    def do_snapshot(self, snapshot):
        width = self.get_width()
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width * 2, 160)
        ctx = cairo.Context(surface)
        ctx.scale(2, 2)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        tint = rgba(self.color if self.color and self.level else "75859a")
        opacity = self.level / 100
        for r, row in enumerate(self.ROWS):
            widths = row[self.index]
            unit = width / sum(widths)
            left = 0
            for factor in widths:
                w = unit * factor - 5
                x, y = left + 2, r * 13 + 3
                ctx.rectangle(x, y, w, 8)
                ctx.set_line_width(2)
                ctx.set_source_rgb(0.2, 0.24, 0.3)
                ctx.stroke_preserve()
                ctx.set_source_rgb(0.065, 0.088, 0.12)
                ctx.fill_preserve()
                ctx.set_source_rgba(tint.red, tint.green, tint.blue, 0.20 + 0.76 * opacity)
                ctx.set_line_width(1.3)
                ctx.stroke()
                ctx.set_source_rgba(tint.red, tint.green, tint.blue, 0.25 * opacity)
                ctx.rectangle(x, y, w, 8)
                ctx.fill()
                ctx.set_source_rgba(tint.red, tint.green, tint.blue, 0.24 + 0.76 * opacity)
                ctx.rectangle(x + w / 2 - 2 * factor, y + 3, 4 * factor, 2)
                ctx.fill()
                left += unit * factor
        surface.flush()
        fmt = (Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED if sys.byteorder == "little"
               else Gdk.MemoryFormat.A8R8G8B8_PREMULTIPLIED)
        data = GLib.Bytes.new(bytes(surface.get_data()))
        texture = Gdk.MemoryTexture.new(width * 2, 160, fmt, data, surface.get_stride())
        bounds = Graphene.Rect()
        bounds.init(0, 0, width, 80)
        snapshot.append_texture(texture, bounds)


class KeyboardPage(Gtk.Box):
    def __init__(self, window):
        from .widgets import box, button, label, space

        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.window = window
        self.state = KeyboardState()
        self.unlocked = self.dirty = self.timeout_dirty = False
        self.syncing = True
        self.modes = ()
        self.selected_zone = 0
        self.colors = [SWATCHES["Ice Blue"]] * 4
        self.effect_color = self.colors[0]
        self.saved = clean_presets(window.config.get("rgb"))
        self.message = label("Checking keyboard capabilities…", "muted", wrap=True)
        self.append(self.message)
        self.confirmed = label(style="muted")
        self.power = describe(Gtk.Switch(valign=Gtk.Align.CENTER), "Keyboard lighting")
        title = box(label("Four-zone lighting", "fan-name"), self.confirmed,
                    space(), label("Lighting", "muted"), self.power, gap=10)
        self.keys, self.zone_buttons = [], []
        preview = box(gap=6, homogeneous=True)
        for i in range(4):
            keys = KeyGroup(i)
            badge = label(f"Zone {i + 1}", halign=Gtk.Align.CENTER)
            tile = button(box(keys, badge, vertical=True, gap=4),
                          lambda n=i: self.choose_zone(n), "mode")
            preview.append(tile)
            self.zone_buttons.append(tile)
            self.keys.append(keys)

        self.effect = describe(Gtk.DropDown(), "Lighting effect")
        self.level = describe(Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 100, 1),
                              "Keyboard brightness")
        self.level.set_hexpand(True)
        self.level.set_value(100)
        self.level.set_round_digits(0)
        self.percent = label(style="power", width_chars=5)
        options = box(label("Effect", "muted"), self.effect, space(),
                      label("Brightness", "muted"), self.level, self.percent, gap=10)
        self.speed = describe(Gtk.SpinButton.new_with_range(0, 9, 1), "Effect speed")
        self.speed.set_value(5)
        self.direction = describe(Gtk.DropDown.new_from_strings(["Right to left", "Left to right"]),
                                  "Effect direction")
        self.direction_name = label("Direction", "muted")
        self.motion = box(label("Speed", "muted"), self.speed,
                          self.direction_name, self.direction, gap=10)
        self.color_title = label(style="power")
        self.hex = describe(Gtk.Entry(width_chars=8, max_width_chars=9, max_length=16), "Hex color")
        self.hex.set_tooltip_text("Six hex digits, for example #60DFFF")
        if hasattr(Gtk, "ColorDialogButton"):
            self.picker = Gtk.ColorDialogButton.new(Gtk.ColorDialog(with_alpha=False))
        else:
            self.picker = Gtk.ColorButton(use_alpha=False)
        describe(self.picker, "Choose a color")
        self.all_zones = button(label("Set all zones"), self.spread_color)
        self.color_controls = box(self.color_title, self.picker, self.hex, self.all_zones, gap=10)
        self.hint = label(style="muted", wrap=True, hexpand=True)
        self.revert = button(label("Reset"), self.reset)
        self.apply = button(label("Apply lighting"), self.apply_lighting, "primary")
        actions = box(self.hint, self.revert, self.apply, gap=10)
        self.editor = box(title, preview, options, self.motion, self.color_controls,
                          box(style="divider"), actions, gap=12, vertical=True, style="card")
        self.append(self.editor)

        swatches = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE,
                               min_children_per_line=2, max_children_per_line=6)
        for name, color in SWATCHES.items():
            dot = label()
            dot.set_markup(f'<span foreground="#{color}">●</span>')
            swatches.append(button(box(dot, label(name), gap=6), lambda c=color: self.static(c),
                                   tip=f"Preview {name} on all zones"))
        self.name = describe(Gtk.Entry(placeholder_text="Preset name", max_length=24,
                                       width_chars=14, hexpand=True), "Preset name")
        self.save_button = button(label("Save preview"), self.save_preset)
        self.presets = describe(Gtk.DropDown(hexpand=True), "Saved presets")
        self.load = button(label("Load"), self.load_preset)
        self.remove = button(label("Delete"), self.delete_preset)
        self.preset_status = label(style="muted", wrap=True)
        self.local = box(label("Saved on this device", "muted"), self.presets, self.load,
                         self.remove, gap=8)
        self.presets_card = box(label("Color presets", "fan-name"), swatches, self.local,
                                box(self.name, self.save_button, gap=8), self.preset_status,
                                vertical=True, style="card", gap=10)
        self.swatches = swatches
        self.append(self.presets_card)
        self.timeout = describe(Gtk.Switch(valign=Gtk.Align.CENTER), "Backlight timeout")
        self.timeout_apply = button(label("Apply timeout"), self.apply_timeout)
        self.timeout_state = label(style="muted", wrap=True)
        self.timeout_card = box(box(label("Backlight timeout", "fan-name"), self.timeout_state,
                                    vertical=True, gap=4), space(), self.timeout,
                                self.timeout_apply, gap=14, style="card")
        self.append(self.timeout_card)

        self.effect.connect("notify::selected", self.change)
        self.speed.connect("value-changed", self.change)
        self.direction.connect("notify::selected", self.change)
        self.level.connect("value-changed", self.change)
        self.power.connect("notify::active", self.change)
        self.timeout.connect("notify::active", self.change)
        self.picker.connect("notify::rgba", self.pick)
        self.hex.connect("changed", self.enter_color)
        self.syncing = False
        self.refresh_presets()
        self.refresh(self.state, False)

    @property
    def mode(self):
        index = self.effect.get_selected()
        return self.modes[index] if index < len(self.modes) else 0

    def refresh(self, state, unlocked):
        state = state or KeyboardState()
        self.unlocked = unlocked
        previous, self.state = self.state, state
        modes = ((0,) if state.zones_available else ()) + (
            tuple(range(1, len(EFFECTS))) if state.effects_available else ())
        self.editor.set_visible(state.supported)
        self.presets_card.set_visible(state.supported)
        self.timeout_card.set_visible(state.timeout is not None)
        self.message.set_visible(not state.supported)
        if not state.supported:
            detected = state.zones_available or state.effects_available
            self.message.set_text("Four-zone controls are unavailable for this model or driver."
                                  if detected else "No supported four-zone keyboard was detected.")
        if state.timeout is None or previous.timeout is None:
            self.timeout_dirty = False
        if state.timeout is not None:
            if self.timeout.get_active() == state.timeout:
                self.timeout_dirty = False
            if not self.timeout_dirty or previous.timeout is None:
                self.syncing = True
                self.timeout.set_active(state.timeout)
                self.syncing = False
            current = "On" if state.timeout else "Off"
            self.timeout_state.set_text(f"Currently {current.lower()}  ·  Switch off after 30 seconds of inactivity.")
        self.timeout_apply.set_sensitive(unlocked and self.timeout_dirty)
        if not state.supported:
            self.modes = ()
            return
        if modes != self.modes:
            self.syncing = True
            self.modes = modes
            self.effect.set_model(Gtk.StringList.new([EFFECTS[n] for n in modes]))
            self.effect.set_selected(0)
            self.syncing = False
            self.dirty = False
        if state.current:
            mode = state.effect[0] if state.effect else 0
            level = state.effect[2] if mode else state.brightness
            self.confirmed.set_text(f"Current  ·  {EFFECTS[mode]}  {level}%" if level else "Current  ·  Off")
        else:
            self.confirmed.set_text("Readback unavailable")
        if not self.dirty and previous != state:
            self.reset()
        else:
            self.render()

    def reset(self):
        request = self.state.current
        if not request:
            if 0 in self.modes:
                request = {"op": "zones", "colors": [SWATCHES["Ice Blue"]] * 4, "brightness": 100}
            else:
                request = {"op": "effect", "values": [1, 0, 100, 0, 96, 223, 255]}
        self.populate(request)

    def populate(self, request):
        mode = 0 if request["op"] == "zones" else request["values"][0]
        if mode not in self.modes:
            self.local_message("This preset needs a lighting mode that is unavailable.")
            return
        self.syncing = True
        if mode:
            _, speed, brightness, direction, *rgb = request["values"]
            self.speed.set_value(speed)
            self.direction.set_selected(max(0, direction - 1))
            if mode not in (2, 3):
                self.effect_color = bytes(rgb).hex()
        else:
            brightness = request["brightness"]
            self.colors = request["colors"].copy()
            self.effect_color = self.colors[self.selected_zone]
        self.effect.set_selected(self.modes.index(mode))
        self.level.set_value(brightness or 100)
        self.power.set_active(brightness > 0)
        self.syncing = False
        self.sync_color()
        self.render()

    def request(self):
        level = int(self.level.get_value()) if self.power.get_active() else 0
        if self.mode == 0:
            return {"op": "zones", "colors": self.colors.copy(), "brightness": level}
        speed = self.speed.get_value_as_int() if self.mode != 1 else 0
        direction = self.direction.get_selected() + 1 if self.mode in (3, 4) else 0
        rgb = "000000" if self.mode in (2, 3) else self.effect_color
        return {"op": "effect", "values": [self.mode, speed, level, direction, *bytes.fromhex(rgb)]}

    def render(self):
        if not self.state.supported:
            return
        request = self.request()
        valid = self.mode in (2, 3) or hex_color(self.hex.get_text()) is not None
        self.dirty = not valid or self.state.current != request
        level = int(self.level.get_value()) if self.power.get_active() else 0
        self.level.set_sensitive(self.power.get_active())
        self.percent.set_text(f"{level}%")
        colors = self.colors if self.mode == 0 else [self.effect_color] * 4
        if self.mode in (2, 3):
            colors = ["ed5da7", "b582ff", "509dff", "2cefd1"]
        for n, tile in enumerate(self.zone_buttons):
            self.keys[n].paint(colors[n], level)
            active = self.mode == 0 and self.selected_zone == n
            tile.set_sensitive(0 in self.modes)
            (tile.add_css_class if active else tile.remove_css_class)("chosen")
            tile.update_state([Gtk.AccessibleState.PRESSED], [int(active)])
            tile.set_tooltip_text(f"Zone {n + 1}  ·  #{colors[n].upper()}" if self.mode == 0
                                  else "Switch to static colors to edit this zone")
        self.motion.set_visible(self.mode >= 2)
        self.direction.set_visible(self.mode in (3, 4))
        self.direction_name.set_visible(self.mode in (3, 4))
        self.color_controls.set_visible(self.mode not in (2, 3))
        self.color_title.set_text(f"Zone {self.selected_zone + 1}" if self.mode == 0 else "Effect color")
        self.all_zones.set_visible(self.mode == 0)
        self.all_zones.set_sensitive(valid)
        self.swatches.set_visible(0 in self.modes)
        self.apply.set_sensitive(self.unlocked and self.dirty and valid)
        self.save_button.set_sensitive(valid)
        self.revert.set_sensitive(self.dirty and self.state.current is not None)
        if not valid:
            text = "Enter six hex digits, for example #60DFFF."
        elif not self.unlocked:
            text = "Preview only. Unlock controls to apply changes."
        elif self.mode:
            text = "Effects use the entire keyboard. Preview shows colors only."
        else:
            text = "Select a zone to edit its color. Apply to update the keyboard."
        self.hint.set_text(text)

    def change(self, source, *_):
        if self.syncing:
            return
        if source == self.timeout:
            self.timeout_dirty = self.timeout.get_active() != self.state.timeout
            self.timeout_apply.set_sensitive(self.unlocked and self.timeout_dirty)
            return
        if source == self.effect:
            self.sync_color()
        self.render()

    def choose_zone(self, index):
        if 0 not in self.modes:
            return
        self.selected_zone = index
        if self.mode:
            self.effect.set_selected(self.modes.index(0))
        self.sync_color()
        self.render()

    def sync_color(self):
        color = self.effect_color if self.mode else self.colors[self.selected_zone]
        self.syncing = True
        self.hex.set_text("#" + color.upper())
        self.picker.set_rgba(rgba(color))
        self.syncing = False

    def pick(self, picker, *_):
        if not self.syncing:
            rgb = picker.get_rgba()
            self.hex.set_text("#" + bytes(round(n * 255) for n in (rgb.red, rgb.green, rgb.blue)).hex().upper())

    def enter_color(self, entry):
        if self.syncing:
            return
        color = hex_color(entry.get_text())
        if color:
            if self.mode:
                self.effect_color = color
            else:
                self.colors[self.selected_zone] = color
            self.syncing = True
            self.picker.set_rgba(rgba(color))
            self.syncing = False
        self.render()

    def static(self, color):
        self.syncing = True
        self.effect.set_selected(self.modes.index(0))
        self.colors = [color] * 4
        self.effect_color = color
        self.power.set_active(True)
        self.syncing = False
        self.sync_color()
        self.render()

    def spread_color(self):
        self.colors = [self.colors[self.selected_zone]] * 4
        self.render()

    def apply_lighting(self):
        if (self.state.supported and self.unlocked and self.apply.get_sensitive()
                and valid_preset(self.request())):
            self.window.submit(self.request(), "Lighting applied.")

    def apply_timeout(self):
        if self.unlocked and self.timeout_dirty and self.state.timeout is not None:
            self.window.submit({"op": "timeout", "enabled": self.timeout.get_active()},
                               "Backlight timeout updated.")

    def local_message(self, text):
        self.preset_status.set_visible(bool(text))
        self.preset_status.set_text(text)

    def refresh_presets(self):
        self.names = sorted(self.saved, key=str.casefold)
        self.presets.set_model(Gtk.StringList.new(self.names))
        self.local.set_visible(bool(self.names))
        self.local_message("")

    def save_preset(self):
        name = self.name.get_text().strip()
        if not name or not name.isprintable() or name in self.saved:
            self.local_message("Enter a new, unique preset name.")
            return
        if len(self.saved) >= MAX_PRESETS:
            self.local_message(f"You can save up to {MAX_PRESETS} presets.")
            return
        if not self.save_button.get_sensitive() or not valid_preset(self.request()):
            return
        self.saved[name] = self.request()
        self.window.config["rgb"] = self.saved.copy()
        self.window.save_config()
        self.name.set_text("")
        self.refresh_presets()
        self.presets.set_selected(self.names.index(name))
        self.local_message(f"Saved {name}.")

    def load_preset(self):
        name = self.names[self.presets.get_selected()]
        self.local_message("")
        self.populate(self.saved[name])

    def delete_preset(self):
        name = self.names[self.presets.get_selected()]
        del self.saved[name]
        self.window.config["rgb"] = self.saved.copy()
        self.window.save_config()
        self.refresh_presets()
        self.local_message(f"Deleted {name}.")
