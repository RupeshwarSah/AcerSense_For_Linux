"""Diagnostics use a positive field list, never a dump of local state."""
from pathlib import Path
import json
import os
import re

from . import __version__, session
from .widgets import V, Gtk, box, button, label, space

FEATURES = ("temperatures", "graphics", "rpm", "charge", "backlight", "fan", "battery",
            "timeout", "zones", "effect", "profile", "brightness", "start", "end",
            "conservation", "charge_type")


def preview(state, snap, errors):
    report = state.report
    kernel = re.match(r"[0-9]{1,3}\.[0-9]{1,3}(?:\.[0-9]{1,3})?", report.kernel)
    return json.dumps({
        "vane": __version__, "kernel_series": kernel[0] if kernel else None,
        "backend": report.group if report.group in ("predator_sense", "nitro_sense") else "Linux",
        "monitoring": [k for k in FEATURES if k in report.capabilities and not report.permits(k)],
        "controls": [k for k in FEATURES if report.permits(k)],
        "fan_channels": len(state.fans), "battery_count": len(snap.batteries),
        "driver_notices": len(report.issues), "recent_notice_count": len(errors)
    }, indent=2) + "\n"


def export(path, body):
    """Write a new private file. No replacement, symlink following or network API."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as output:
        output.write(body)
        output.flush()
        os.fsync(output.fileno())


def security(state):
    try:
        verified = session.trusted(session.HELPER, 0o755) and session.trusted(session.POLICY, 0o644)
    except OSError:
        verified = False
    kind = session.installation() if verified else None
    version = {"legacy": "V1 · PHN16-71 compatibility", "current": "V5 · current"}.get(
        kind, "Missing or incompatible")
    owner = "root:root 0755 / 0644 verified" if verified else "Ownership or modes unverified"
    auth = "pkexec present · desktop agent required" if os.access("/usr/bin/pkexec", os.X_OK) else "pkexec missing"
    ops = ", ".join(op for op in FEATURES if state.report.permits(op)) or "None"
    return f"Helper  ·  {version}\nFiles  ·  {owner}\nPolicyKit  ·  {auth}\nEligible operations  ·  {ops}"


class Diagnostics(Gtk.Box):
    def __init__(self, window):
        super().__init__(orientation=V, spacing=16)
        self.window = window
        self.health = label(style="power", selectable=True, wrap=True)
        self.recent = label(style="muted", selectable=True, wrap=True)
        self.append(box(label("Driver checks", "heading"), self.health, vertical=True, gap=12, style="card"))
        self.append(box(label("Recent notices", "fan-name"), self.recent,
                        vertical=True, gap=12, style="card"))
        self.body = label(style="command", selectable=True, wrap=True)
        self.write = button(label("Save report…"), self.save, "primary")
        self.append(box(box(label("Local report", "heading"), space(), self.write),
                        label("Only the preview below will be saved. Device names, paths, error text and "
                              "account information stay out of the file. No upload.", "muted", wrap=True),
                        self.body, vertical=True, gap=12, style="card"))

    def refresh(self):
        win = self.window
        report = win.state.report
        if not report:
            self.write.set_sensitive(False)
            return
        page = win.stack.get_visible_child_name()
        if page in ("Settings", "Diagnostics"):
            win.settings.security.set_text(security(win.state))
        if page != "Diagnostics":
            return
        text = [f"{report.model}  ·  Linux {report.kernel}",
                "Detected modules  ·  " + (", ".join(report.drivers) or "No recognized module"),
                "Profile provider  ·  " + win.state.backend]
        if report.services:
            text.append("Active services  ·  " + ", ".join(report.services))
        text.extend(report.issues or ["No driver conflicts detected by Vane."])
        if not win.available:
            text.append("Compatible helper unavailable. See Security in Settings.")
        self.health.set_text("\n".join(text))
        self.recent.set_text("\n".join(reversed(win.errors)) or "No recent notices.")
        self.write.set_sensitive(True)
        self.body.set_text(preview(win.state, win.snapshot, win.errors))

    def save(self):
        body = self.body.get_text()
        picker = Gtk.FileChooserNative.new("Save local report", self.window,
                                           Gtk.FileChooserAction.SAVE, "Save", "Cancel")
        picker.set_current_name("vane-report.json")

        def selected(dialog, response):
            if response == Gtk.ResponseType.ACCEPT:
                target = dialog.get_file()
                try:
                    if not target or not target.is_native() or not target.get_path():
                        raise OSError
                    export(Path(target.get_path()), body)
                    self.window.show_error("Local report saved.", True)
                except OSError:
                    self.window.show_error("Choose a new filename in a writable local folder.")
            dialog.destroy()
        picker.connect("response", selected)
        picker.show()
