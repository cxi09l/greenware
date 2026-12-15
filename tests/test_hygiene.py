"""M1-09: repository hygiene (keep() opt-in, dir(greenware), CLI help markup)."""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import greenware
from engines import common
from greenware.ops.table import load_all


def test_keep_is_opt_in_and_leaves_evidence_clean_by_default(tmp_path, monkeypatch):
    fake_evidence = tmp_path / "evidence"
    monkeypatch.setattr(common, "EVIDENCE", fake_evidence)
    monkeypatch.delenv("GREENWARE_WRITE_EVIDENCE", raising=False)

    common.keep("M1-09-test", {"sample.json": {"ok": True}})
    assert not fake_evidence.exists()

    monkeypatch.setenv("GREENWARE_WRITE_EVIDENCE", "1")
    common.keep("M1-09-test", {"sample.json": {"ok": True}})
    assert (fake_evidence / "M1-09-test" / "sample.json").is_file()


TESTS = Path(__file__).resolve().parent
# Calls that write: the receiver for methods (path.write_text), the destination argument for functions.
WRITE_METHODS = {"write_text", "write_bytes", "mkdir", "touch", "unlink", "rmdir"}
DESTINATIONS = {
    "copyfile": (1, "dst"), "copy": (1, "dst"), "copy2": (1, "dst"), "copytree": (1, "dst"),
    "move": (1, "dst"), "rmtree": (0, "path"), "makedirs": (0, "name"), "save": (0, "fp"),
}


def _argument(call, index, keyword):
    if len(call.args) > index:
        return call.args[index]
    return next((item.value for item in call.keywords if item.arg == keyword), None)


def _names_evidence(node: ast.AST, tainted: set[str]) -> bool:
    """Whether an expression names somewhere under the repository's evidence/ folder: a string whose first path
    part is evidence, or a name already bound to such a path."""
    for sub in ast.walk(node):
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            if sub.value.replace("\\", "/").split("/")[0] == "evidence":
                return True
        if isinstance(sub, ast.Name) and sub.id in tainted:
            return True
        if isinstance(sub, ast.Attribute) and sub.attr == "EVIDENCE":
            return True
    return False


def direct_evidence_writes(path: Path) -> list[str]:
    """Each line in a test source that writes under evidence/ other than through keep()."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    tainted = {name.asname or name.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
               for name in node.names if name.name == "EVIDENCE"}
    changed = True
    while changed:  # names bound to an evidence path, and names bound from those, to a fixed point
        changed = False
        for node in ast.walk(tree):
            targets, value = [], None
            if isinstance(node, ast.Assign):
                targets, value = node.targets, node.value
            elif isinstance(node, (ast.AnnAssign, ast.AugAssign)) and node.value is not None:
                targets, value = [node.target], node.value
            elif isinstance(node, (ast.For, ast.comprehension)):
                targets, value = [node.target], node.iter
            elif isinstance(node, ast.withitem) and node.optional_vars is not None:
                targets, value = [node.optional_vars], node.context_expr
            if value is None or not _names_evidence(value, tainted):
                continue
            for target in targets:
                for name in ast.walk(target):
                    if isinstance(name, ast.Name) and name.id not in tainted:
                        tainted.add(name.id)
                        changed = True
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func, target = node.func, None
        method = isinstance(func, ast.Attribute)
        name = func.attr if method else func.id if isinstance(func, ast.Name) else ""
        if method and name in WRITE_METHODS:
            target = func.value
        elif name in DESTINATIONS:
            target = _argument(node, *DESTINATIONS[name])
        elif method and name in ("replace", "rename"):
            if isinstance(func.value, ast.Name) and func.value.id == "os":
                target = _argument(node, 1, "dst")
            elif len(node.args) <= 1:
                target = _argument(node, 0, "target")
        elif name == "open":
            builtin = not method or isinstance(func.value, ast.Name) and func.value.id in ("io", "builtins")
            mode = _argument(node, int(builtin), "mode")
            if isinstance(mode, ast.Constant) and isinstance(mode.value, str) and any(m in mode.value for m in "wax+"):
                target = _argument(node, 0, "file") if builtin else func.value
        if target is not None and _names_evidence(target, tainted):
            shown = path.relative_to(TESTS).as_posix() if path.is_relative_to(TESTS) else path.name
            found.append(f"{shown}:{node.lineno}")
    return found


def test_no_test_writes_tracked_evidence_except_through_keep():
    """Spec: tests write tracked evidence through keep() only, and only when GREENWARE_WRITE_EVIDENCE=1. An ordinary
    engine run writes under out/. Any other write under evidence/ from tests/ dirties the repository."""
    keeper = TESTS / "engines" / "common.py"
    found = [hit for path in sorted(TESTS.rglob("*.py")) if path != keeper for hit in direct_evidence_writes(path)]
    assert found == [], "tests that write under evidence/ without keep(): " + ", ".join(found)


def test_the_evidence_scan_sees_each_kind_of_write(tmp_path):
    """The scan above catches a direct write, a copy into evidence/ and a helper's write, and lets reads and copies
    out of evidence/ pass."""
    sample = tmp_path / "sample.py"
    sample.write_text(
        "import shutil\nfrom pathlib import Path\nROOT = Path('.')\nKEPT = ROOT / 'evidence/M0-02'\n"
        "def a():\n    folder = ROOT / 'evidence' / 'x'\n    folder.mkdir()\n    (folder / 'r.json').write_text('{}')\n"
        "def b(run):\n    dest = ROOT / 'evidence' / 'y'\n    shutil.copyfile(run / 'f', dest / 'f')\n"
        "def c(out):\n    shutil.copyfile(KEPT / 'box.json', out / 'receipt.json')\n"
        "    (out / 'x').write_text((KEPT / 'r.json').read_text().replace('a', 'b'))\n"
        "    (out / 'y').replace(KEPT / 'y')\n",
        encoding="utf-8")
    assert direct_evidence_writes(sample) == ["sample.py:7", "sample.py:8", "sample.py:11", "sample.py:15"]


def test_evidence_scan_recognizes_aliases_and_keyword_destinations(tmp_path):
    sample = tmp_path / "writes.py"
    sample.write_text(
        "from engines.common import EVIDENCE as kept\n"
        "p = kept / 'case'\n"
        "(p / 'r').open(mode='w')\n"
        "im.save(p / 'out.png')\n"
        "shutil.copy(src=source, dst=p / 'copy')\n"
        "os.replace(source, p / 'final')\n"
        "(p / 'readonly').open('rb')\n"
        "shutil.copy(src=p / 'source', dst=other)\n",
        encoding="utf-8",
    )
    assert direct_evidence_writes(sample) == [f"writes.py:{n}" for n in (3, 4, 5, 6)]


def test_dir_greenware_lists_all_public_operations_and_helpers():
    names = set(dir(greenware))
    ops = set(load_all())
    assert ops <= names
    assert {"Asset", "geom", "box", "sphere", "sweep", "revolve", "join", "intersect", "mesh", "discover"} <= names


def test_matrix_cli_help_renders_angle_brackets_cleanly():
    proc = subprocess.run(
        [sys.executable, "-m", "greenware", "matrix", "--help"],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    out = proc.stdout + proc.stderr
    assert "<bundle>/matrix/<engine>/" in out
    assert "out/<asset>" in out
