"""NODE-NAMES: a moving part's node is named after its group.

A node was `<group>_<part id>`, so a part declared earlier renamed every moving part after it: in the cabinet
handoff trial an unrelated part turned `door_11` into `door_12`, and Update placed asset refused the revision.
A group's only moving part now takes the group's name; a group with several numbers them within the group, in
the order declared; moving parts that would share a name, or take the asset's, are refused."""
from __future__ import annotations

import json

from helpers.three_ways import sdk, three_ways

HEAD = "from greenware import Asset, box, hinge, slide\n\n\ndef build(p):\n"


def _program(workspace, asset: str, body: str) -> str:
    path = workspace / "programs" / f"{asset}.gw.py"
    path.write_text(HEAD + f"    a = Asset('{asset}')\n" + body + "    return a\n", encoding="utf-8")
    return f"programs/{asset}.gw.py"


def _nodes(workspace, asset: str, body: str) -> dict:
    """Each joint's node and parent, each socket's parent, by part id."""
    r = sdk("build", program=_program(workspace, asset, body))
    side = json.loads((workspace / r["bundle"] / f"{asset}.gw.json").read_text(encoding="utf-8"))
    return {"joints": {j["part"]: (j["node"], j["parent"]) for j in side["joints"]},
            "sockets": {s["node"]: s["parent"] for s in side.get("attachments", [])}}


CABINET = ("    body = a.part(box(0.8, 0.4, 0.6), group='case', material='wood')\n"
           "{before}"
           "    door = a.part(box(0.4, 0.02, 0.5), group='door', material='wood', on=body, at=(-0.2, -0.2, 0.05),\n"
           "                  moves=hinge('z', (-100, 0)))\n"
           "    a.attach('tag', on=door, at=(0.1, 0, 0.3))\n"
           "    a.part(box(0.3, 0.3, 0.1), group='drawer', material='wood', on=body, at=(0.2, 0, 0.4),\n"
           "           moves=slide('-y', (0, 0.25)))\n")


def test_lone_moving_parts_and_their_sockets_take_group_names(workspace):
    n = _nodes(workspace, "cab", CABINET.format(before=""))
    assert n["joints"] == {1: ("door", "cab"), 2: ("drawer", "cab")}, n
    assert n["sockets"] == {"socket_tag": "door"}, n


def test_a_part_declared_earlier_renames_nothing(workspace):
    """The trial's case: a stationary part before the door, and one in the door's own group that does not move."""
    plain = _nodes(workspace, "cab", CABINET.format(before=""))
    plinth = "    a.part(box(0.8, 0.4, 0.02), group='plinth', material='wood', at=(0, 0, -0.02))\n"
    trim = "    a.part(box(0.4, 0.01, 0.01), group='door', material='wood', on=body, at=(-0.2, -0.21, 0.6))\n"
    for before in (plinth, trim, plinth + trim):
        moved = _nodes(workspace, "cab", CABINET.format(before=before))
        assert sorted(moved["joints"].values()) == sorted(plain["joints"].values()), (before, moved)
        assert moved["sockets"] == plain["sockets"], (before, moved)


def test_a_groups_moving_parts_are_numbered_within_it_in_declared_order(workspace):
    body = ("    body = a.part(box(1, 1, 1), group='case', material='wood')\n"
            "    a.part(box(0.1, 0.1, 0.1), group='knob', material='wood', on=body)\n"
            "    a.part(box(0.2, 0.1, 0.2), group='flap', material='wood', on=body, at=(-0.3, 0, 0.5),\n"
            "           moves=hinge('x', (0, 90)))\n"
            "    a.part(box(0.2, 0.1, 0.2), group='lid', material='wood', on=body, at=(0, 0, 1),\n"
            "           moves=hinge('x', (0, 90)))\n"
            "    a.part(box(0.2, 0.1, 0.2), group='flap', material='wood', on=body, at=(0.3, 0, 0.5),\n"
            "           moves=hinge('x', (0, 90)))\n")
    n = _nodes(workspace, "box3", body)
    assert n["joints"] == {2: ("flap_1", "box3"), 3: ("lid", "box3"), 4: ("flap_2", "box3")}, n


def test_moving_parts_whose_names_would_clash_are_refused(workspace):
    """Group `flap` with two moving parts makes `flap_1`, which group `flap_1`'s own moving part would also take."""
    clash = ("    body = a.part(box(1, 1, 1), group='case', material='wood')\n"
             "    for x, g in ((-0.3, 'flap'), (0.3, 'flap'), (0, 'flap_1')):\n"
             "        a.part(box(0.2, 0.1, 0.2), group=g, material='wood', on=body, at=(x, 0, 1),\n"
             "               moves=hinge('x', (0, 90)))\n")
    r = three_ways("build", program=_program(workspace, "clash", clash))
    assert r["error"]["code"] == "BAD_RECORD" and "flap_1" in r["error"]["message"], r
    own = ("    body = a.part(box(1, 1, 1), group='case', material='wood')\n"
           "    a.part(box(0.2, 0.1, 0.2), group='same', material='wood', on=body, moves=hinge('x', (0, 90)))\n")
    r = three_ways("build", program=_program(workspace, "same", own))
    assert r["error"]["code"] == "BAD_RECORD" and "asset's own name" in r["error"]["message"], r
