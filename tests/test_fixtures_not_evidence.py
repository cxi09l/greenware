"""M1-60: no test reads a file under evidence/. A file a test needs is kept under tests/fixtures/, so the fast suite
passes from a checkout that has no evidence/ folder."""
from __future__ import annotations

import ast
import os
from pathlib import Path

TESTS = Path(__file__).resolve().parent

# Tests that may name evidence/. These only stop
# or direct writes there (tests/test_hygiene.py holds that rule) and read nothing.
# They are named by their path under tests/, so a file of the same name elsewhere is not let through.
EXEMPT = {
    "test_hygiene.py",
    "engines/common.py",
}
# A path built from one of these starts in a scratch folder, not in the repository.
SCRATCH = ("tmp", "workspace", "home")


def _leftmost(node: ast.AST) -> ast.AST:
    while isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        node = node.left
    return node


def _scratch_rooted(node: ast.AST) -> bool:
    start = _leftmost(node)
    text = ast.unparse(start).lower()
    return any(word in text for word in SCRATCH)


def _is_text(node: ast.AST, value: str) -> bool:
    return isinstance(node, ast.Constant) and node.value == value


def _under_evidence(text: str) -> bool:
    """Whether a string names a path below evidence/: it starts with evidence/, also after ./ or ../ parts."""
    parts = text.replace("\\", "/").split("/")
    while parts and parts[0] in (".", ".."):
        parts.pop(0)
    return len(parts) > 1 and parts[0] == "evidence"


def _joined_part(node: ast.AST) -> bool:
    """A piece of text handed to a join that is the evidence folder, or a path below it."""
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and (
        node.value.replace("\\", "/").strip("/") == "evidence" or _under_evidence(node.value))


def _join_call(node: ast.Call) -> tuple[ast.AST, list[ast.AST]] | None:
    """For path.joinpath(...) or os.path.join(...): where the path starts, and the parts joined onto it."""
    func = node.func
    if isinstance(func, ast.Attribute) and func.attr == "joinpath":
        return func.value, list(node.args)
    if isinstance(func, ast.Attribute) and func.attr == "join" and ast.unparse(func.value).endswith("path") and node.args:
        return node.args[0], list(node.args[1:])
    return None


def _relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(TESTS).as_posix()
    except ValueError:
        return path.name


def evidence_reads(path: Path) -> list[str]:
    """Each line in a test source that names a path under the repository's evidence/ folder: a string that starts
    with evidence/ (also after ./ or ../), an "evidence" part joined to a path with the / operator, joinpath or
    os.path.join, or an f-string holding /evidence/. Docstrings are skipped."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docstrings.add(id(first.value))
    lines = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            if _under_evidence(node.value):
                lines.add(node.lineno)
        if isinstance(node, ast.JoinedStr):
            for piece in node.values:
                if isinstance(piece, ast.Constant) and "/evidence/" in str(piece.value).replace("\\", "/"):
                    lines.add(node.lineno)
        if isinstance(node, ast.Call) and (joined := _join_call(node)) is not None:
            start, parts = joined
            if any(_joined_part(part) for part in parts) and not _scratch_rooted(start):
                lines.add(node.lineno)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div) and _is_text(node.right, "evidence"):
            if not _scratch_rooted(node.left):
                lines.add(node.lineno)
    return [f"{_relative(path)}:{n}" for n in sorted(lines)]


def _sources():
    """Test sources, leaving the fixtures folder alone (it holds data)."""
    found = []
    for folder, names, files in os.walk(TESTS):
        names[:] = [n for n in names if n not in ("fixtures", "__pycache__")]  # never walk into fixtures
        found += [Path(folder) / f for f in files if f.endswith(".py")]
    return found


def test_no_test_reads_a_path_under_evidence():
    found = [hit for path in sorted(_sources()) if _relative(path) not in EXEMPT for hit in evidence_reads(path)]
    assert found == [], "tests that read under evidence/ (keep a copy under tests/fixtures/): " + ", ".join(found)


def test_the_scan_sees_each_way_to_name_evidence(tmp_path):
    sample = tmp_path / "sample.py"
    sample.write_text(
        '"""A docstring may say evidence/M0-02."""\n'
        "from pathlib import Path\n"
        "ROOT = Path('.')\n"
        "A = ROOT / 'evidence/M0-02'\n"
        "B = ROOT / 'evidence' / 'M0-02'\n"
        "C = Path(__file__).resolve().parents[1] / 'evidence' / 'x'\n"
        "D = 'evidence\\\\M0-02\\\\box.json'\n"
        "E = tmp_path / 'evidence'\n"
        "F = ROOT / 'tests/fixtures/x'\n"
        "G = 'a missing interface evidence'\n"
        "H = ROOT.joinpath('evidence', 'M0-02')\n"
        "I = os.path.join(ROOT, 'evidence', 'M0-02')\n"
        "J = f'{ROOT}/evidence/M0-02'\n"
        "K = './evidence/x'\n"
        "L = '../evidence/x'\n"
        "M = tmp_path.joinpath('evidence', 'x')\n"
        "N = os.path.join(tmp_path, 'evidence', 'x')\n"
        "O = f'{ROOT}/tests/fixtures/x'\n"
        "P = ROOT.joinpath('tests', 'fixtures')\n",
        encoding="utf-8",
    )
    assert evidence_reads(sample) == ["sample.py:4", "sample.py:5", "sample.py:6", "sample.py:7", "sample.py:11",
                                      "sample.py:12", "sample.py:13", "sample.py:14", "sample.py:15"]


def test_the_exempt_list_goes_by_path_under_tests_not_bare_name():
    for entry in EXEMPT:
        assert (TESTS / entry).is_file(), entry
    elsewhere = TESTS / "fixtures" / "other"
    assert _relative(elsewhere / "common.py") not in EXEMPT
    assert _relative(TESTS / "engines" / "common.py") in EXEMPT
