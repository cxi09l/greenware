"""M1-58: a placed Blender asset updates in place when its revision adds a part before or after a mount and a drawer."""
import json

import pytest

from engines.common import keep
from engines.test_blender_saved_update import DRAWER_UNIT, _blender
from greenware.ops.build import build
from helpers.three_ways import cli, mcp, sdk

pytestmark = [pytest.mark.engine, pytest.mark.blender]

BODY = '    body = unit.part('
ADDED = '    unit.part(box(0.06, 0.02, 0.06), group={group!r}, material="wood", at=(0.1, -0.16, 0.3){key})\n'


@pytest.fixture
def unit(workspace):
    """Builds one revision of the drawer unit, with a part declared before its body and its drawer, or last, if asked."""
    def revision(name, *, group=None, key="", last=False):
        text = DRAWER_UNIT.replace('    return unit\n', '    unit.attach("top", on=body, at=(0, 0, 0.4))\n    return unit\n')
        if group is not None:
            at = "    return unit\n" if last else BODY
            text = text.replace(at, ADDED.format(group=group, key=key) + at)
            assert text.count(ADDED.split("{")[0]) == 1
        program = workspace / "programs/drawer_unit.gw.py"
        program.write_text(text, encoding="utf-8")
        return workspace / build(str(program), out=str(workspace / name)).bundle / "drawer_unit.gw.json"

    return revision


def _rows(sidecar):
    side = json.loads(sidecar.read_text(encoding="utf-8"))
    return {row["node"]: row for row in side["attachments"] + side["joints"]}


def _updates_in_place(workspace, placed, revised, *, later=1):
    blend = workspace / "kitchen.blend"
    original = _blender(workspace, "place", blend, placed)["scene"]
    updated = _blender(workspace, "apply", blend, revised)
    assert updated["before"] == original and updated["same_ids"] and updated["retry"] == updated["scene"], updated
    assert updated["scene"]["second"] == original["second"], "the other placement changed"
    before, after = original["placed"], updated["scene"]["placed"]
    assert after["sidecar"] == json.loads(revised.read_text(encoding="utf-8"))
    assert after["meshes"] == _blender(workspace, "clean", revised)
    assert after["meshes"]["root"]["triangles"] == before["meshes"]["root"]["triangles"] + 12
    changed = {field for field in before if before[field] != after[field]}
    assert changed == {"sidecar", "meshes"} | ({"socket_metadata"} if later else set()), changed
    assert after["socket_metadata"]["part"] == before["socket_metadata"]["part"] + later
    assert _blender(workspace, "reopen", blend)["scene"] == updated["scene"]
    return {"before": before, "after": after}


def test_a_part_declared_before_a_mount_and_a_drawer_updates_in_place(workspace, unit):
    placed, revised = unit("A"), unit("B", group="trim")
    old, new = _rows(placed), _rows(revised)
    assert all(new[node]["part"] == row["part"] + 1 and new[node]["key"] == row["key"] for node, row in old.items())
    seen = _updates_in_place(workspace, placed, revised)
    keep("M1-58", {"blender.part-keys.json": {
        "rows": {"before": old, "after": new},
        "objects": seen["after"]["ids"], "same_objects": seen["after"]["ids"] == seen["before"]["ids"]}})


@pytest.mark.parametrize("group", ["body", "drawer"])
def test_a_part_declared_last_in_a_mounts_group_updates_in_place(workspace, unit, group):
    """`body` and `drawer` each held one part, with a mount on it, so this used to be refused."""
    _updates_in_place(workspace, unit("A"), unit("B", group=group, last=True), later=0)


def test_a_part_of_a_mounts_group_with_its_own_key_updates_in_place(workspace, unit):
    _updates_in_place(workspace, unit("A"), unit("B", group="body", key=', key="trim"'))


def test_a_part_of_a_mounts_group_without_a_key_is_refused_with_the_step(workspace, unit):
    blend = workspace / "kitchen.blend"
    original = _blender(workspace, "place", blend, unit("A"))["scene"]
    refused = _blender(workspace, "incompatible", blend, unit("B", group="body"))
    assert "needs a key= of its own" in refused["refusal"], refused
    assert refused["scene"] == original and refused["same_ids"], refused


def test_a_placement_saved_before_rows_had_keys_updates_in_place(workspace, unit, monkeypatch):
    from greenware.bundle import write

    with monkeypatch.context() as older:
        for name in ("attachments_table", "joints_table"):
            table = getattr(write, name)
            older.setattr(write, name, lambda *args, table=table: [
                {k: v for k, v in row.items() if k != "key"} for row in table(*args)])
        placed = unit("A")
    assert not any("key" in row for row in _rows(placed).values())
    _updates_in_place(workspace, placed, unit("B", group="trim"))


@pytest.mark.parametrize("key", ["drawer", "drawer_1", "front"])
def test_an_older_placement_whose_drawer_had_a_key_updates_in_place(workspace, unit, monkeypatch, key):
    """Its rows do not say the drawer had a key, and its node's name is one its group could have given."""
    from greenware.bundle import write

    keyed = DRAWER_UNIT.replace("moves=slide(", f"key={key!r}, moves=slide(")
    assert keyed != DRAWER_UNIT
    monkeypatch.setitem(globals(), "DRAWER_UNIT", keyed)
    with monkeypatch.context() as older:
        for name in ("attachments_table", "joints_table"):
            table = getattr(write, name)
            older.setattr(write, name, lambda *args, table=table: [
                {k: v for k, v in row.items() if k != "key"} for row in table(*args)])
        placed = unit("A")
    _updates_in_place(workspace, placed, unit("B", group="trim"))


def test_an_older_placement_whose_mount_moves_to_another_group_is_refused(workspace, unit, monkeypatch):
    from greenware.bundle import write

    two = DRAWER_UNIT.replace("    unit.attach(", '    knob = unit.part(box(0.02, 0.02, 0.02), group="knob", '
                              'material="metal", on=drawer, at=(0, -0.07, 0.02))\n    unit.attach(')
    monkeypatch.setitem(globals(), "DRAWER_UNIT", two)
    with monkeypatch.context() as older:
        for name in ("attachments_table", "joints_table"):
            table = getattr(write, name)
            older.setattr(write, name, lambda *args, table=table: [
                {k: v for k, v in row.items() if k != "key"} for row in table(*args)])
        placed = unit("A")
    monkeypatch.setitem(globals(), "DRAWER_UNIT", two.replace('attach("grip", on=drawer', 'attach("grip", on=knob'))
    blend = workspace / "kitchen.blend"
    original = _blender(workspace, "place", blend, placed)["scene"]
    refused = _blender(workspace, "incompatible", blend, unit("B"))
    assert refused["scene"] == original and refused["same_ids"], refused


def test_every_way_in_updates_the_saved_scene(workspace, unit):
    """`update` through the SDK, the CLI and MCP: each writes a revised scene and reopens it in a fresh Blender."""
    placed, revised = unit("A"), unit("B", group="trim")
    fingerprint = json.loads(revised.read_text(encoding="utf-8"))["fingerprint"]
    blend = workspace / "kitchen.blend"
    before = _blender(workspace, "place", blend, placed)["scene"]["placed"]
    for name, call in (("sdk", sdk), ("cli", cli), ("mcp", mcp)):
        answer = call("update", bundle=str(revised.parent), scene=str(blend), engine="blender",
                      placement=before["ids"][0][0], out=f"revised-{name}")
        assert answer.get("reopened") and answer["fingerprint"] == fingerprint, answer
        scene = _blender(workspace, "reopen", (workspace / answer["scene"]).resolve())["scene"]["placed"]
        assert scene["ids"] == before["ids"], name
        assert scene["socket_metadata"]["part"] == before["socket_metadata"]["part"] + 1, name
