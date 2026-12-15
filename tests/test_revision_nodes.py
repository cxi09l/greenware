"""`check` names each moving part's node in what moved.

`check` compared each level's primitives keyed by material name alone, so the cabinet's eight primitives
collapsed to its last wood and its last metal one. Widening the cabinet moved the body, the lid and the door and
`check` reported nothing that moved. It now compares by node and material, names the node in every entry, and
reports a node's own place and turn when they move."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from engines.common import keep
from helpers.three_ways import sdk, three_ways

CABINET = "programs/cabinet.gw.py"


def _entries(report: dict) -> dict:
    """(node, material, value) -> the entry. An entry for the asset's root names no node, as before."""
    out = {}
    for m in report["moved"]:
        assert m.get("node", "") is not None, m
        out[(m.get("node"), m.get("material"), m["value"])] = m
    return out


def test_widening_the_cabinet_names_the_body_the_lid_and_the_door(workspace):
    built = sdk("build", program=CABINET)
    r = three_ways("check", bundle=built["bundle"], params={"width": 1.2})
    assert not r["ok"]
    moved = _entries(r)
    body, lid = moved[(None, "wood", "position")], moved[("lid", "wood", "position")]
    assert body["level"] == lid["level"] == 0
    assert abs(body["largest"] - 0.2) < 1e-4 and abs(lid["largest"] - 0.2) < 1e-4, (body, lid)  # 0.2 m a side
    door = moved[("door", None, "place")]  # the door's box is the same; its hinge is 0.2 m further out
    assert abs(door["largest"] - 0.2) < 1e-4, door
    assert {node for node, _, _ in moved} == {None, "lid", "door"}, sorted(moved, key=str)
    assert r["groups"].get("0") == "body" and r["groups"].get("5") == "lid", r["groups"]
    keep("M0-09", {"cabinet.check-width.json": r})


def test_turning_the_body_turns_every_node_on_it(workspace):
    built = sdk("build", program=CABINET)
    turned = Path("turned/cabinet.gw.py")  # a program is named for its asset
    turned.parent.mkdir()
    text = Path(CABINET).read_text(encoding="utf-8")
    assert text.count("turn=(0, 0, 25)") == 1
    turned.write_text(text.replace("turn=(0, 0, 25)", "turn=(0, 0, 30)"), encoding="utf-8")
    r = three_ways("check", bundle=built["bundle"], program=str(turned))
    moved = _entries(r)
    on_body = {"door", "drawer", "lid", "panel"}  # the flap rides on the lid, which turns it
    turns = {node: m for (node, _, value), m in moved.items() if value == "turn"}
    assert set(turns) == on_body, sorted(turns)
    for node, m in turns.items():
        assert abs(m["largest"] - 5.0) < 1e-3, (node, m)  # degrees
    assert (None, "wood", "position") in moved
    assert not [k for k in moved if k[0] == "flap"], sorted(moved, key=str)
    keep("M0-17", {"cabinet.check-turned.json": r})


def test_the_cli_names_the_node(workspace):
    built = sdk("build", program=CABINET)
    run = [sys.executable, "-m", "greenware", "check", "--bundle", built["bundle"], "--params", '{"width": 1.2}']
    bad = subprocess.run(run, capture_output=True, text=True)
    assert bad.returncode == 2, bad.stderr
    lines = bad.stdout.splitlines()
    assert any(line.startswith("moved") and "level 0  wood  position: 24 of 24 vertices" in line for line in lines)
    assert any("level 0  lid  wood  position: " in line for line in lines), bad.stdout
    assert any("level 0  door  place: moved 200 mm" in line for line in lines), bad.stdout
    text = Path("cabinet.check-width.txt")
    text.write_text(bad.stdout, encoding="utf-8")
    keep("M0-09", {"cabinet.check-width.txt": text})



LIKE_CHECK = (("node", "place", "turn", "level"), ("material", "vertices", "index", "position"))  # 5 fit with part


def _valued(workspace, names) -> str:
    values = ", ".join(f"'{n}': p.v" for n in names)
    (workspace / "programs" / "valued.gw.py").write_text(
        "from greenware import Asset, box\n\nPARAMS = {'v': 0.25}\n\n\ndef build(p):\n    a = Asset('valued')\n"
        f"    a.part(box(0.4, 0.3, 0.2), group='body', material='wood', values={{{values}}})\n    return a\n",
        encoding="utf-8")
    return "programs/valued.gw.py"


@pytest.mark.parametrize("names", LIKE_CHECK)
def test_authored_values_named_like_checks_own_entries_read_as_values(workspace, names):
    built = sdk("build", program=_valued(workspace, names))
    r = three_ways("check", bundle=built["bundle"], params={"v": 0.75})
    assert not r["ok"]
    named = {m["value"]: m for m in r["moved"] if m.get("named")}
    assert sorted(named) == sorted(names), r["moved"]
    for name, m in named.items():
        assert m["material"] == "wood" and "node" not in m and (m["moved"], m["of"]) == (24, 24), m
        assert abs(m["largest"] - 0.5) < 1e-6, m
    assert not [m for m in r["moved"] if not m.get("named")], r["moved"]  # no geometry moved
    run = [sys.executable, "-m", "greenware", "check", "--bundle", built["bundle"], "--params", '{"v": 0.75}']
    lines = subprocess.run(run, capture_output=True, text=True).stdout.splitlines()
    for name in names:
        (line,) = [x for x in lines if x.startswith("moved") and f"  value {name}:" in x]
        assert "level 0  wood  value " in line and "24 of 24 vertices, largest 0.5" in line, line
        assert " mm" not in line and "degrees" not in line, line


def _hinged(workspace) -> str:
    (workspace / "programs" / "hinged.gw.py").write_text(
        "from greenware import Asset, box, hinge\n\nPARAMS = {'angle': 180.0}\n\n\ndef build(p):\n"
        "    a = Asset('hinged')\n    body = a.part(box(1, 1, 1), group='body', material='wood')\n"
        "    a.part(box(0.2, 0.4, 0.1), group='lid', material='wood', on=body, at=(0.3, 0, 1), turn=(0, 0, p.angle),\n"
        "           moves=hinge('x', angle=(0, 90)))\n    return a\n", encoding="utf-8")
    return "programs/hinged.gw.py"


def test_a_half_turn_stored_with_the_other_sign_is_not_a_turn(workspace):
    built = sdk("build", program=_hinged(workspace))
    r = three_ways("check", bundle=built["bundle"], params={"angle": -180.0})
    turns = [m for m in r["moved"] if m["value"] == "turn"]
    assert turns == [], r["moved"]
    (stored,) = [m for m in r["moved"] if m.get("node") and m["material"] is None]  # the node's own entry
    assert stored["value"] == "node" and stored["moved"] == 0 and "same turn" in stored["detail"], stored
    # a real turn still reads as one, in degrees
    r = three_ways("check", bundle=built["bundle"], params={"angle": 170.0})
    (turn,) = [m for m in r["moved"] if m["value"] == "turn"]
    assert abs(turn["largest"] - 10.0) < 1e-3 and turn["moved"] == 1, turn
