"""Native widgets shared by all Vane pages."""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

V = Gtk.Orientation.VERTICAL
H = Gtk.Orientation.HORIZONTAL
CENTER = Gtk.Align.CENTER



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
