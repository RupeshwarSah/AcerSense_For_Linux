"""Small local source and artifact checks. Does not scan for CVEs."""
import ast
import hashlib
import pathlib
import runpy
import sys


root = pathlib.Path(__file__).resolve().parents[1]
if sys.flags.optimize:
    raise SystemExit("Run without -O to enable all source checks")
pins = runpy.run_path(str(root / "setup-helper.py"))["DIGESTS"]
for file, digest in pins.items():
    assert hashlib.sha256((root / "helper" / file).read_bytes()).hexdigest() == digest
sources = [*root.glob("*.py"), *root.glob("helper/*.py"), *root.glob("vane/**/*.py"),
           *root.glob("tools/*.py"), root / "packaging/build.py", root / "packaging/vane"]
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
if sys.argv[1:]:
    release = runpy.run_path(str(root / "tools/release.py"))
    inputs = {}
    for name in release["FILES"]:
        path = root / name
        if path.resolve(strict=True) != path or not path.is_file():
            raise ValueError(f"Unexpected source: {path}")
        inputs[name] = path.read_bytes()
    for file in sys.argv[1:]:
        release["check"](file, inputs)
        print(file, len(inputs), "files verified against the source tree")
