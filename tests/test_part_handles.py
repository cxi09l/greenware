"""A part's handle belongs to the asset that made it.

A regression case made two assets and gave the first one's handle to the second: the second placed a child and a
socket on its own first part, since a handle was only an id and a group. `part`, `parts` and `attach` now refuse
another asset's handle, naming the asset it came from. Handles of the same asset keep working."""
from __future__ import annotations

import dataclasses

import pytest

from greenware import Asset, box
from helpers.three_ways import three_ways


def _two():
    """Two assets whose first parts share an id and a group."""
    first, second = Asset("first"), Asset("second")
    theirs = first.part(box(1, 1, 1), group="body", material="wood")
    ours = second.part(box(1, 1, 1), group="body", material="wood")
    return first, second, theirs, ours


def _record(asset: Asset) -> dict:
    return asset.to_record(source="", params={})


def test_part_refuses_another_assets_handle():
    _, second, theirs, _ = _two()
    with pytest.raises(ValueError, match="asset 'first'") as e:
        second.part(box(0.1, 0.1, 0.1), group="knob", material="metal", on=theirs)
    assert "body" in str(e.value) and "second" in str(e.value), e.value
    assert [p["group"] for p in _record(second)["parts"]] == ["body"]  # nothing added


def test_parts_refuses_another_assets_handle_and_adds_none():
    _, second, theirs, ours = _two()
    with pytest.raises(ValueError, match="asset 'first'"):
        second.parts(box(0.1, 0.1, 0.1), group="knob", material="metal", on=[ours, theirs], at=[(0, 0, 1), (0, 0, 2)])
    with pytest.raises(ValueError, match="asset 'first'"):
        second.parts(box(0.1, 0.1, 0.1), group="knob", material="metal", on=theirs, at=[(0, 0, 1), (0, 0, 2)])
    assert [p["group"] for p in _record(second)["parts"]] == ["body"]  # all or nothing


def test_attach_refuses_another_assets_handle():
    _, second, theirs, _ = _two()
    with pytest.raises(ValueError, match="asset 'first'"):
        second.attach("grip", on=theirs, at=(0, 0, 0.5))
    assert "attachments" not in _record(second)


def test_the_same_assets_handles_keep_working():
    first, second, theirs, ours = _two()
    knob = second.part(box(0.1, 0.1, 0.1), group="knob", material="metal", on=ours, at=(0, 0, 0.5))
    second.parts(box(0.05, 0.05, 0.05), group="stud", material="metal", on=[ours, knob], at=[(0, 0, 1), (0, 0, 2)])
    second.attach("grip", on=knob)
    first.attach("grip", on=theirs)
    rec = _record(second)
    assert [(p["group"], p.get("on")) for p in rec["parts"]] == [("body", None), ("knob", 0), ("stud", 0), ("stud", 1)]
    assert rec["attachments"] == [{"name": "grip", "on": 1}]
    assert _record(first)["attachments"] == [{"name": "grip", "on": 0}]


def test_twin_assets_of_one_name_keep_their_own_handles():
    """Two assets of the same name are still two assets: a handle is not passed between them by name."""
    a, b = Asset("tree"), Asset("tree")
    trunk = a.part(box(1, 1, 1), group="trunk", material="wood")
    b.part(box(1, 1, 1), group="trunk", material="wood")
    with pytest.raises(ValueError, match="another asset 'tree'"):
        b.part(box(0.1, 0.1, 0.1), group="branch", material="wood", on=trunk)


def test_a_program_that_mixes_handles_fails_its_build_every_way_in(workspace):
    (workspace / "programs" / "mixed.gw.py").write_text(
        "from greenware import Asset, box\n\n\ndef build(p):\n"
        "    other = Asset('first')\n"
        "    theirs = other.part(box(1, 1, 1), group='body', material='wood')\n"
        "    a = Asset('mixed')\n"
        "    a.part(box(1, 1, 1), group='body', material='wood')\n"
        "    a.attach('grip', on=theirs)\n"
        "    return a\n", encoding="utf-8")
    r = three_ways("build", program="programs/mixed.gw.py")
    assert r["error"]["code"] == "PROGRAM_FAILED", r
    assert "asset 'first'" in r["error"]["message"], r["error"]




def test_a_copied_handle_with_another_id_is_refused():
    _, second, _, ours = _two()
    for bad in (dataclasses.replace(ours, id=-1), dataclasses.replace(ours, id=5)):
        with pytest.raises(ValueError, match="on= must be a part"):
            second.part(box(0.1, 0.1, 0.1), group="knob", material="metal", on=bad)
        with pytest.raises(ValueError, match="on= must be a part"):
            second.parts(box(0.1, 0.1, 0.1), group="knob", material="metal", on=[ours, bad], at=[(0, 0, 1)] * 2)
        with pytest.raises(ValueError, match="on= must be a part"):
            second.attach("grip", on=bad)
    assert [p["group"] for p in _record(second)["parts"]] == ["body"] and "attachments" not in _record(second)


def test_twin_assets_handles_are_unequal_and_hash_apart():
    a, b = Asset("tree"), Asset("tree")
    ra = a.part(box(1, 1, 1), group="trunk", material="wood")
    rb = b.part(box(1, 1, 1), group="trunk", material="wood")
    assert ra != rb and len({ra, rb}) == 2 and len({ra: 1, rb: 2}) == 2
    assert ra == dataclasses.replace(ra) and hash(ra) == hash(dataclasses.replace(ra))


def test_batch_parents_must_exist_before_any_part_is_added():
    asset = Asset("siblings")
    shape = box(0.1, 0.1, 0.1)
    body = asset.part(shape, group="body", material="wood")
    future = dataclasses.replace(body, id=body.id + 1)
    with pytest.raises(ValueError, match="part already added"):
        asset.parts(shape, group="body", material="wood", on=[body, future])
    assert [p["id"] for p in _record(asset)["parts"]] == [body.id]

    bone = asset.bone("root", length=1)
    children = asset.parts(shape, group="body", material="wood", on=[body, None, bone])
    assert [ref.id for ref in children] == [1, 2, 3]
    assert [(p.get("on"), p.get("bone")) for p in _record(asset)["parts"][1:]] == [
        (body.id, None), (None, None), (None, "root")]


def test_build_refuses_a_parent_first_created_inside_the_batch(workspace):
    program = workspace / "programs" / "siblings.gw.py"
    program.write_text(
        "from dataclasses import replace\nfrom greenware import Asset, box\n\n\n"
        "def build(p):\n"
        "    asset = Asset('siblings')\n"
        "    shape = box(0.1, 0.1, 0.1)\n"
        "    body = asset.part(shape, group='body', material='wood')\n"
        "    asset.parts(shape, group='body', material='wood', on=[body, replace(body, id=1)])\n"
        "    return asset\n", encoding="utf-8")
    result = three_ways("build", program="programs/siblings.gw.py")
    assert "error" in result and result["error"]["code"] == "PROGRAM_FAILED", result
    assert "part already added" in result["error"]["message"]
