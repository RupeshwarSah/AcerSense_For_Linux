"""Small local source and artifact checks. Does not scan for CVEs."""
import ast
import hashlib
import pathlib
import runpy
import stat
import sys
from zipfile import ZipFile

root = pathlib.Path(__file__).resolve().parents[1]
assert not sys.flags.optimize
pins = runpy.run_path(str(root / "setup-helper.py"))["DIGESTS"]
for file, digest in pins.items():
    assert hashlib.sha256((root / "helper" / file).read_bytes()).hexdigest() == digest
sources = [*root.glob("*.py"), *root.glob("helper/*.py"), *root.glob("vane/**/*.py")]
for path in sources:
    tree = ast.parse(path.read_bytes())
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            assert ast.unparse(node.func) not in ("eval", "exec", "os.system", "os.popen"), path
            assert not any(k.arg == "shell" and not (isinstance(k.value, ast.Constant)
                           and k.value.value is False) for k in node.keywords), path
        if path.name == "control.py" and isinstance(node, (ast.Import, ast.ImportFrom)):
            modules = [n.name for n in node.names] if isinstance(node, ast.Import) else [node.module]
            assert all(m and m.split(".")[0] in (set(sys.stdlib_module_names) | {"gi"})
                       and m not in ("subprocess", "pickle", "socket", "importlib") for m in modules), path
print(len(sources), "source files checked, helper and policy pins match")
for file in sys.argv[1:]:
    with ZipFile(file) as z:
        assert z.testzip() is None
        for member in z.infolist():
            path = pathlib.PurePosixPath(member.filename)
            assert not path.is_absolute() and not stat.S_ISLNK(member.external_attr >> 16)
            assert not set(path.parts).intersection({".git", "..", "__pycache__", ".local", "what_i_did.md"})
            assert path.name.lower() != "readme.md" and path.suffix != ".pyc"
        print(file, len(z.namelist()), "entries verified")
