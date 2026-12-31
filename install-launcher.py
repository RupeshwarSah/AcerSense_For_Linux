#!/usr/bin/python3
"""Register this checkout in the current user's Linux application menu."""

import os
from pathlib import Path

root = Path(__file__).resolve().parent
folder = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share") / "applications"
folder.mkdir(parents=True, exist_ok=True)
target = folder / "dev.vane.Vane.desktop"
if any(char in str(root) for char in '\n\r"$`\\%'):
    raise SystemExit("Move Vane to a simple path before registering the launcher.")
entry = f"""[Desktop Entry]
Type=Application
Name=Vane
Comment=Manage laptop profiles and prepare fan commands
Exec="{root / 'run.sh'}"
Icon={root / 'vane' / 'vane.svg'}
Terminal=false
Categories=System;Monitor;
Keywords=Fan;Predator;Cooling;Performance;RPM;
"""
if target.exists() and target.read_text() != entry:
    raise SystemExit(f"A different launcher already exists at {target}")
target.write_text(entry)
print(target)
