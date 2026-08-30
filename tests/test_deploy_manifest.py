"""sync.sh must copy every module the device actually imports.

A module missing from the manifest fails at import on the board with an
ImportError, long after the host tests all passed.
"""

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent


def manifest():
    for line in (ROOT / "sync.sh").read_text().splitlines():
        if line.startswith("MODULES="):
            return set(line.split('"')[1].split())
    raise AssertionError("no MODULES= line in sync.sh")


def device_imports():
    """Local modules imported by main.py, resolved transitively."""
    seen, queue = set(), ["main.py"]
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        src = (ROOT / name).read_text()
        for mod in re.findall(r"^\s*import (\w+)", src, re.M):
            if (ROOT / (mod + ".py")).exists():
                queue.append(mod + ".py")
    return seen


def test_every_imported_module_is_deployed():
    missing = device_imports() - manifest()
    assert not missing, "sync.sh does not copy: %s" % sorted(missing)


def test_manifest_has_no_phantom_files():
    for name in manifest():
        assert (ROOT / name).exists(), "sync.sh copies missing file: %s" % name


def test_boot_py_is_deployed():
    # Without it auto-reload stays on and the copy race returns.
    assert "boot.py" in manifest()
