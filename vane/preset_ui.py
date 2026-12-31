"""Explicit preview followed by serial, confirmed changes on the current session."""
from threading import Thread
from gi.repository import GLib

from . import hardware, presets
from .widgets import Gtk, V, box, button, label, space


class PresetPage(Gtk.Box):
    def __init__(self, win):
        super().__init__(orientation=V, spacing=16)
        self.win, self.data = win, win.config["workflows"]
        self.append(label("Save a group of settings and review each change before applying it. "
                          "Presets never run at startup.", "muted", wrap=True))
        self.name = Gtk.Entry(placeholder_text="Name, e.g. Quiet study", max_length=32, hexpand=True)
        self.form = box(box(self.name, button(label("Save preset"), self.save, "primary"), gap=12),
                        vertical=True, gap=12, style="card")
        self.append(self.form)
        self.inputs = {}
        for key, title, values in (
            ("profile", "System profile", list(hardware.MODES)),
            ("fan", "Cooling", ["Automatic", "High", "Use Cooling targets"]),
            ("battery", "80% charge limit", ["On", "Off"]),
            ("lighting", "Keyboard", ["Use current lighting"])):
            menu = Gtk.DropDown.new_from_strings(["Keep unchanged"] + values)
            menu.update_property([Gtk.AccessibleProperty.LABEL], [title])
            row = box(label(title, "value"), space(), menu)
            self.inputs[key] = menu
            self.form.append(row)
        self.hint = label(style="muted", wrap=True)
        self.form.append(self.hint)
        self.append(label("Saved presets", "heading"))
        self.listing = box(vertical=True, gap=10)
        self.append(self.listing)
        self.outcome = label(style="power", wrap=True, selectable=True)
        self.append(self.outcome)
        self.render()

    def render(self):
        while self.listing.get_first_child():
            self.listing.remove(self.listing.get_first_child())
        if not self.data:
            self.listing.append(label("No presets saved yet.", "muted"))
        for name, item in self.data.items():
            line = box(label(name, "fan-name", wrap=True), space(),
                       button(label("Delete"), lambda n=name: self.remove(n)),
                       button(label("Review"), lambda n=name: self.review(n)), gap=12, style="card")
            self.listing.append(line)

    def refresh(self):
        state = self.win.state
        has_light = self.win.kb and self.win.kb.current
        self.led = next((c for c in state.report.extras.get("controls", ()) if c.op == "brightness"),
                        None) if state.report else None
        for key, enabled in (("profile", state.modes), ("fan", state.applied),
                             ("lighting", has_light or self.led), ("battery", state.limiter is not None)):
            self.inputs[key].get_parent().set_visible(bool(enabled))
            if not enabled:
                self.inputs[key].set_selected(0)
        self.hint.set_text("Available profiles  ·  " + (", ".join(state.modes) or "None") +
                           ("\nCooling targets use the two sliders. Use Automatic with Quiet." if state.applied else ""))
        self.set_sensitive(not self.win.busy)

    def save(self):
        name = self.name.get_text().strip()
        if not name or not name.isprintable() or name in self.data or len(self.data) >= presets.LIMIT:
            self.win.show_error("Enter a unique name. You can save up to 16 presets.")
            return
        values = {k: v.get_selected() for k, v in self.inputs.items()}
        item = {}
        if values["profile"]:
            item["profile"] = hardware.MODES[values["profile"] - 1]
        if values["fan"]:
            item["fan"] = [[0, 0], [100, 100], list(self.win.fans.targets)][values["fan"] - 1]
        if values["battery"]:
            item["battery"] = values["battery"] == 1
        if values["lighting"]:
            if self.led:
                item["brightness"] = self.led.value
            elif self.win.kb and self.win.kb.current:
                item["lighting"] = self.win.kb.current
        try:
            presets.plan(item, self.win.state)
        except (ValueError, RuntimeError) as exc:
            self.win.show_error(str(exc) if item else "Choose at least one setting.")
            return
        self.data[name] = item
        self.name.set_text("")
        self.win.save_config()
        self.render()

    def remove(self, name):
        self.data.pop(name)
        self.win.save_config()
        self.render()

    def review(self, name):
        win = self.win
        item = self.data[name]
        try:
            actions = presets.plan(item, win.state)
        except (ValueError, RuntimeError) as exc:
            win.show_error(str(exc))
            return
        text = "\n".join(f"{i}.  {title}" for i, (title, _) in enumerate(actions, 1))
        text += "\n\nIf a step fails, earlier changes may remain. No automatic rollback."
        if not win.writable:
            text += "\nUnlock controls to apply."
        dialog = Gtk.MessageDialog(transient_for=win, modal=True, destroy_with_parent=True,
                                   text=name, secondary_text=text)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        if win.writable:
            dialog.add_button("Apply preset", Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        child = win.session.child

        def answer(d, response):
            d.destroy()
            if (response != Gtk.ResponseType.ACCEPT or not win.writable or not child
                    or win.session.child is not child or win.closed):
                return
            win.busy = True
            win.refresh()
            self.outcome.set_text("Checking current hardware…")
            Thread(target=self.preflight, args=(item, actions, child), daemon=True).start()

        dialog.connect("response", answer)
        dialog.present()

    def preflight(self, item, actions, child):
        try:
            state = hardware.inspect_system()
            ok = presets.plan(item, state) == actions
        except (OSError, RuntimeError, ValueError):
            ok = False
        GLib.idle_add(self.execute, actions, child, ok)

    def execute(self, actions, child, ok):
        win = self.win
        completed = []

        def finish(reason):
            if win.closed:
                return
            win.busy = False
            win.reset_targets = True
            detail = f"{len(completed)} of {len(actions)} confirmed."
            self.outcome.set_text("\n".join(completed + [detail, reason]))
            win.show_error(detail + " " + reason, not reason)
            win.refresh()
            win.manual_refresh()

        def advance():
            if win.closed:
                return
            if not ok or win.session.child is not child or not win.session.unlocked:
                finish("Hardware or session changed. Review the preset again.")
                return
            if len(completed) == len(actions):
                finish("")
                return
            title, req = actions[len(completed)]
            self.outcome.set_text("Applying " + title)

            def done(status, error):
                if status != "confirmed":
                    finish(title + " · " + (error or "Readback unavailable. Check current settings."))
                    return
                completed.append(title)
                win.remember(req)
                advance()
            win.session.request(req, done)
        advance()
