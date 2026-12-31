#!/usr/bin/python3 -ISB
"""As your desktop user: ./setup-helper.py install | update | remove | verify"""
import fcntl
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import sys

BASE = Path(__file__).resolve().parent / "helper"
FILES = (
    ("dev.vane.Vane.policy", Path("/usr/share/polkit-1/actions/dev.vane.Vane.policy"), 0o644),
    ("control.py", Path("/usr/libexec/vane-helper"), 0o755),
)
DIGESTS = {"control.py": "3bd33eab9d9e31093e73a2e0993a33b0140d92c6a5ebc26a2ffa6bab1c0199fc", "dev.vane.Vane.policy": "35cb822948897374175421634e5e867e0e52f771570352cfbdd43e6fa918fe34"}


def trusted(path, mode):
    for parent in path.parents:
        st = parent.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid or st.st_mode & 0o022:
            raise SystemExit(f"Unsafe directory: {parent}")
    try:
        st = path.lstat()
    except FileNotFoundError:
        return False
    if (not stat.S_ISREG(st.st_mode) or st.st_uid or st.st_gid or st.st_nlink != 1
            or stat.S_IMODE(st.st_mode) != mode):
        raise SystemExit(f"Unexpected owner, permissions or file type: {path}")
    return True


def source(name):
    if BASE.is_symlink():
        raise SystemExit("Refusing a linked directory")
    fd = os.open(BASE / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise SystemExit("Expected regular file")
        data = handle.read(65537)
    if hashlib.sha256(data).hexdigest() != DIGESTS[name]:
        raise SystemExit(f"Review required: source digest mismatch for {name}")
    return data


def elevate(args, stdin=subprocess.DEVNULL):
    subprocess.run(["/usr/bin/pkexec", "--disable-internal-agent", *args],
                   stdin=stdin, check=True, cwd="/", env={"PATH": "/usr/bin:/bin"})


def install(data, target, mode):
    # Pass only sealed, reviewed bytes to the system install utility.
    fd = os.memfd_create("vane-install", os.MFD_ALLOW_SEALING | os.MFD_CLOEXEC)
    try:
        if os.write(fd, data) != len(data):
            raise SystemExit("Short write")
        fcntl.fcntl(fd, fcntl.F_ADD_SEALS, fcntl.F_SEAL_SEAL | fcntl.F_SEAL_SHRINK |
                    fcntl.F_SEAL_GROW | fcntl.F_SEAL_WRITE)
        os.lseek(fd, 0, os.SEEK_SET)
        elevate(["/usr/bin/install", "-o", "root", "-g", "root", "-m", f"{mode:04o}",
                 "-T", "/dev/stdin", str(target)], fd)
    finally:
        os.close(fd)


def main(action):
    if os.geteuid() == 0:
        raise SystemExit("Run this tool as your normal desktop user.")
    for name, target, mode in FILES:
        exists = trusted(target, mode)
        if action != "remove":
            data = source(name)
            if exists and action == "install" and target.read_bytes() != data:
                raise SystemExit(f"{target} differs. Review before choosing update.")
    for name, target, mode in (reversed(FILES) if action == "remove" else FILES):
        exists = trusted(target, mode)
        if action == "remove":
            if exists:
                elevate(["/usr/bin/unlink", str(target)])
            if os.path.lexists(target):
                raise SystemExit(f"Removal failed: {target}")
            print("Removed", target)
            continue
        data = source(name)
        if exists and target.read_bytes() != data and action == "install":
            raise SystemExit(f"{target} differs. Review before choosing update.")
        if action != "verify" and (not exists or target.read_bytes() != data):
            install(data, target, mode)
        if not trusted(target, mode) or target.read_bytes() != data:
            raise SystemExit(f"Missing or incorrect installation: {target}")
        print(f"Verified root:root {mode:04o} {target}")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("install", "update", "remove", "verify"):
        sys.exit(__doc__)
    try:
        main(sys.argv[1])
    except (OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Setup stopped: {exc}. Run verify to check for partial installation.")
