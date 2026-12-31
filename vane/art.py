"""Resolution-independent symbols and fan dials, drawn only on demand."""

from math import cos, pi, sin

import sys

import cairo
from gi.repository import Gdk, GLib, Gtk

ICE = (0.27, 0.88, 0.84)
IRIS = (0.65, 0.62, 1)
MUTED = (0.69, 0.74, 0.81)
INK = (0.035, 0.105, 0.125)
TAU = pi * 2


class Graphic(Gtk.Image):
    """Draw at 2× scale without requiring the optional GI Cairo bridge."""

    def __init__(self, size):
        super().__init__(pixel_size=size, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.size = size

    def render(self):
        pixels = self.size * 2
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, pixels, pixels)
        ctx = cairo.Context(surface)
        ctx.scale(2, 2)
        self.draw(ctx, self.size, self.size)
        surface.flush()
        fmt = (Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED if sys.byteorder == "little"
               else Gdk.MemoryFormat.A8R8G8B8_PREMULTIPLIED)
        data = GLib.Bytes.new(bytes(surface.get_data()))
        self.set_from_paintable(Gdk.MemoryTexture.new(pixels, pixels, fmt, data,
                                                      surface.get_stride()))


class Symbol(Graphic):
    def __init__(self, name, size, color=MUTED):
        super().__init__(size)
        self.name = name
        self.color = color
        self.render()

    def tint(self, color):
        if self.color != color:
            self.color = color
            self.render()

    def draw(self, c, w, h):
        c.scale(w / 24, h / 24)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        c.set_line_width(1.8)
        c.set_source_rgb(*self.color)
        if self.name == "Quiet":
            c.move_to(6, 17)
            c.curve_to(-1, 3, 14, 7, 21, 2.8)
            c.curve_to(21.5, 15, 17, 22, 6, 17)
            c.move_to(3, 21)
            c.curve_to(5, 16, 10, 14, 15, 10)
        elif self.name == "Balanced":
            for y, x in [(5, 9), (12, 16), (19, 8)]:
                c.move_to(3, y)
                c.line_to(x - 2.3, y)
                c.move_to(x + 2.3, y)
                c.line_to(21, y)
                c.new_sub_path()
                c.arc(x, y, 2.3, 0, TAU)
        elif self.name == "Performance":
            c.move_to(14, 2)
            for p in [(4, 14), (11, 14), (10, 22), (20, 10), (13, 10)]:
                c.line_to(*p)
            c.close_path()
        elif self.name == "plug":
            for x in (9, 15):
                c.move_to(x, 2)
                c.line_to(x, 7)
            c.move_to(4, 7)
            c.line_to(20, 7)
            c.move_to(6, 7)
            c.line_to(6, 11)
            c.curve_to(6, 19, 18, 19, 18, 11)
            c.line_to(18, 7)
            c.move_to(12, 17)
            c.line_to(12, 22)
        elif self.name == "terminal":
            c.rectangle(2, 4, 20, 16)
            c.move_to(6, 9)
            c.line_to(9, 12)
            c.line_to(6, 15)
            c.move_to(12, 15)
            c.line_to(17, 15)
        elif self.name == "copy":
            c.rectangle(8, 8, 12, 13)
            c.move_to(4, 16)
            c.line_to(4, 3)
            c.line_to(16, 3)
        elif self.name == "check":
            c.move_to(4, 12)
            c.line_to(10, 18)
            c.line_to(20, 6)
        elif self.name == "info":
            c.arc(12, 12, 9, 0, TAU)
            c.move_to(12, 11)
            c.line_to(12, 16)
            c.move_to(12, 7.6)
            c.line_to(12, 7.8)
        c.stroke()


class Rotor(Graphic):
    """The dial shows the draft target. RPM is a separate sensor reading."""

    def __init__(self, color):
        super().__init__(108)
        self.color = color
        self.level = None
        self.running = False
        self.render()

    def update(self, level, running):
        if (level, running) != (self.level, self.running):
            self.level, self.running = level, running
            self.render()

    def draw(self, c, w, h):
        c.translate(w / 2, h / 2)
        c.scale(w / 108, h / 108)
        rgb = self.color if self.running else MUTED
        for i in range(60):
            angle = TAU * i / 60 - pi / 2
            length = 7 if i % 5 == 0 else 4
            c.set_line_width(2 if i % 5 == 0 else 1.4)
            lit = self.level and i < 60 * self.level / 100
            c.set_source_rgba(*rgb, 1 if lit else 0.32 if self.running else 0.16)
            c.move_to((53 - length) * cos(angle), (53 - length) * sin(angle))
            c.line_to(53 * cos(angle), 53 * sin(angle))
            c.stroke()
        c.arc(0, 0, 42, 0, TAU)
        c.set_source_rgb(0.055, 0.074, 0.103)
        c.fill_preserve()
        c.set_source_rgba(*rgb, 0.38)
        c.set_line_width(1)
        c.stroke()
        for _ in range(11):
            blade = cairo.LinearGradient(0, -39, 6, -9)
            blade.add_color_stop_rgba(0, *rgb, 0.92)
            blade.add_color_stop_rgba(0.58, *rgb, 0.52)
            blade.add_color_stop_rgba(1, *rgb, 0.15)
            c.set_source(blade)
            c.move_to(0, -9)
            c.curve_to(-4, -22, 2, -33, 13, -37)
            c.curve_to(18, -36, 24, -32, 27, -27)
            c.curve_to(14, -28, 4, -23, 3, -9)
            c.close_path()
            c.fill()
            c.rotate(TAU / 11)
        c.arc(0, 0, 9, 0, TAU)
        c.set_source_rgba(*rgb, 0.24)
        c.fill_preserve()
        c.set_source_rgb(*rgb)
        c.stroke()
        c.arc(0, 0, 3, 0, TAU)
        c.fill()
