"""Open an editable Bash readline prompt. No GUI path runs a fan command."""

import shutil
import subprocess

from .hardware import fan_command

# Pass every variable as an argument, never as shell source. Do not evaluate
# arbitrary text. Only the exact, validated command shown in the GUI may run.
PROMPT = r"""
printf 'Vane  ·  Press Enter to apply or Ctrl+C to cancel.\n\n'
IFS= read -e -r -i "$1" -p '$ ' line || exit 0
if [[ "$line" != "$1" ]]; then
    printf 'Command changed. Nothing applied. Adjust the sliders in Vane.\n'
elif echo "$2" | sudo tee "$3"; then
    printf 'Fan command sent.\n'
else
    printf 'Fan command failed. Check the driver and permissions.\n'
fi
read -r -p 'Press Enter to close.' _
"""


def terminal_args(path, values):
    command = fan_command(path, values)
    bash = shutil.which("bash")
    if not bash:
        raise RuntimeError("Bash is unavailable. Copy the command instead.")
    prompt = [bash, "--noprofile", "--norc", "-c", PROMPT, "vane",
              command, f"{values[0]},{values[1]}", str(path)]
    for name, options in (
        ("ptyxis", ["--new-window", "--"]),
        ("gnome-terminal", ["--window", "--"]),
        ("kgx", ["--"]),
        ("konsole", ["-e"]),
        ("xfce4-terminal", ["--execute"]),
        ("kitty", []),
        ("alacritty", ["-e"]),
        ("xterm", ["-e"]),
        ("x-terminal-emulator", ["-e"]),
    ):
        binary = shutil.which(name)
        if binary:
            return [binary, *options, *prompt]
    raise RuntimeError("No supported terminal found. Copy the command instead.")


def open_terminal(path, values):
    return subprocess.Popen(terminal_args(path, values), start_new_session=True)
