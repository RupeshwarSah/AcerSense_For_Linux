import sys
import os

if os.geteuid() == 0:
    sys.exit("Start Vane as your normal desktop user.")

# Use the CPU renderer to avoid probing a sleeping dGPU during GTK startup.
os.environ.setdefault("GSK_RENDERER", "broadway" if os.getenv("GDK_BACKEND") == "broadway" else "cairo")

try:
    from .ui import Vane
except (ImportError, ValueError) as exc:
    sys.exit(f"Vane requires Python 3.10+, GTK 4, PyGObject and Pycairo.\n"
             f"On Ubuntu: sudo apt install python3-gi python3-cairo gir1.2-gtk-4.0\n{exc}")

from gi.repository import GLib

GLib.set_prgname("dev.vane.Vane")
GLib.set_application_name("Vane")
sys.exit(Vane().run(sys.argv))
