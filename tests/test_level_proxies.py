"""Far-level stand-ins and occupied-volume guard for block()."""
import hashlib
from pathlib import Path

import numpy as np
import pytest

from greenware import Asset, block, box, drop, hinge, show_from
from greenware.draw.merge import draw_level
from greenware.errors import GreenwareError
from greenware.guide import read_skill
from greenware.levels.rules import level_count, present
from greenware.record.binary import BinaryReader
from greenware.record.schema import PartsRecord
from helpers.three_ways import cli, mcp, sdk, three_ways


def make(name="deck"):
    a = Asset(name)
    a.material("wood")
    return a


def record(a):
    return PartsRecord.model_validate(a.to_record(source="unit", params={}))


def build_level(a, level):
    rec = record(a)
    return draw_level(rec, level, binary=BinaryReader(a.binary_bytes()))


def test_pilot_deck_uses_actual_plank_union_and_one_far_box():
    a = make()
    a.parts(box(0.14, 1.2, 0.05), at=[(i * 0.15, 0, 0.575) for i in range(160)],
            group="deck", material="wood")
    a.levels(count=2, deck=block(1))
    near, far = (build_level(a, i) for i in range(2))
    assert near.triangles == 1920 and far.triangles == 12
    p, q = near.primitives[0].mesh.positions, far.primitives[0].mesh.positions
    np.testing.assert_allclose(p.min(axis=0), q.min(axis=0), atol=1e-12)
    np.testing.assert_allclose(p.max(axis=0), q.max(axis=0), atol=1e-12)
    assert np.ptp(q[:, 0]) == pytest.approx(23.99)


@pytest.mark.parametrize("fraction,passes", [(0.849, False), (0.85, True), (0.851, True)])
def test_block_real_union_fill_on_either_side_of_its_limit(fraction, passes):
    a = make()
    a.parts(box(1, 1, 0.1), at=[(0, 0, 0), (2 / fraction - 1, 0, 0)], group="deck", material="wood")
    a.levels(count=2, deck=block(1))
    if passes:
        assert build_level(a, 1).triangles == 12
    else:
        with pytest.raises(GreenwareError, match="84.9%") as refused:
            build_level(a, 1)
        assert "show_from" in refused.value.next and "85%" in refused.value.message


def test_overlapping_repeats_do_not_make_a_sparse_group_dense():
    a = make()
    for x in (-0.95, 0.95):
        a.parts(box(0.1, 0.1, 1), at=[(x, 0, 0)] * 10, group="posts", material="wood")
    a.levels(count=2, posts=block(1))
    with pytest.raises(GreenwareError, match="10.0%"):
        build_level(a, 1)


def test_rotated_dense_group_uses_a_box_in_its_own_frame():
    a = make()
    parent = a.part(box(0.2, 0.2, 0.2), material="wood", group="parent", at=(2, 3, 0.5), turn=45)
    a.parts(box(0.25, 1, 0.1), group="deck", material="wood", on=parent,
            at=[(i / 4, 0, 0.1) for i in range(5)])
    a.levels(count=2, deck=block(1))
    near, far = (build_level(a, i) for i in range(2))
    assert near.triangles == 72 and far.triangles == 24
    p, q = near.primitives[0].mesh, far.primitives[0].mesh
    # The replacement carries the first source part ID and keeps the rotated deck's occupied bounds.
    pp, qq = p.positions[p.values["part"] > 0], q.positions[q.values["part"] > 0]
    np.testing.assert_allclose(pp.min(axis=0), qq.min(axis=0), atol=1e-12)
    np.testing.assert_allclose(pp.max(axis=0), qq.max(axis=0), atol=1e-12)


def test_show_from_and_block_both_work_at_reachable_level_two():
    b = make()
    b.part(box(0.1, 0.1, 0.1), group="tile", material="wood")
    b.parts(box(0.2, 0.2, 0.1), group="deck", material="wood", at=[(0.2 * i, 0, 0.2) for i in range(5)])
    b.part(box(0.4, 0.4, 0.1), group="standin", material="wood", at=(0, 0, 0.7))
    b.levels(count=4, tile=drop(1), deck=block(2), standin=show_from(2))
    rec = record(b)
    assert level_count(rec) == 3
    assert present(rec, 0) == [True, True, True, True, True, True, False]
    assert present(rec, 1) == [False, True, True, True, True, True, False]
    assert present(rec, 2) == [False, True, False, False, False, False, True]
    assert [build_level(b, i).triangles for i in range(3)] == [72, 60, 24]


@pytest.mark.parametrize("mode", [block, show_from])
def test_explicit_rule_does_not_skip_unchanged_level_one(mode):
    a = make()
    a.part(box(1, 1, 1), group="base", material="wood")
    a.part(box(1, 1, 1), group="explicit", material="wood")
    a.levels(count=4, explicit=mode(2))
    with pytest.raises(ValueError, match="never reached"):
        record(a)


def test_show_from_respects_hidden_parents_then_includes_their_child():
    a = make()
    a.part(box(1, 1, 1), group="base", material="wood")
    parent = a.part(box(1, 1, 1), group="standin", material="wood", at=(0, 0, 2))
    a.part(box(0.2, 0.2, 0.2), group="child", material="wood", on=parent, at=(0, 0, 1))
    a.levels(count=3, standin=show_from(1))
    rec = record(a)
    assert present(rec, 0) == [True, False, False]
    assert present(rec, 1) == [True, True, True]


def test_block_must_not_replace_moving_parts_with_a_rest_frozen_proxy():
    a = make()
    p = a.part(box(1, 1, 0.2), group="lid", material="wood", moves=hinge(axis="x", angle=(0, 60)))
    a.parts(box(0.2, 0.2, 0.2), group="blocks", material="wood", on=p, at=[(i * 0.2, 0, 0) for i in range(3)])
    a.levels(count=2, blocks=block(1))
    with pytest.raises(GreenwareError, match="moving") as refused:
        build_level(a, 1)
    assert "show_from" in refused.value.next


def test_an_explicit_moving_stand_in_still_uses_its_authored_parent():
    a = make()
    lid = a.part(box(0.5, 0.5, 0.1), group="lid", material="wood", moves=hinge(axis="x", angle=(0, 60)))
    a.part(box(0.15, 0.15, 0.2), group="detail", material="wood", on=lid, at=(0.15, 0, 0.15))
    a.part(box(0.15, 0.15, 0.2), group="standin", material="wood", on=lid, at=(0.15, 0, 0.15))
    a.levels(count=2, detail=drop(1), standin=show_from(1))
    first, second = (build_level(a, i).primitives[0] for i in range(2))
    assert first.node == second.node and first.node is not None
    np.testing.assert_allclose(first.mesh.positions, second.mesh.positions)
    assert set(first.mesh.values["part"]) == {0, 1}
    assert set(second.mesh.values["part"]) == {0, 2}


def test_a_show_from_child_does_not_appear_under_a_dropped_parent():
    a = make()
    a.part(box(1, 1, 1), group="base", material="wood")
    parent = a.part(box(1, 1, 1), group="gone", material="wood", at=(0, 0, 2))
    a.part(box(0.2, 0.2, 0.2), group="hidden", material="wood", on=parent, at=(0, 0, 1))
    a.levels(count=3, gone=drop(1), hidden=show_from(1))
    rec = record(a)
    assert present(rec, 0) == [True, True, False]
    assert present(rec, 1) == [True, False, False]


def test_sparse_block_recovery_can_be_followed_through_the_three_routes(workspace):
    program = Path("programs/standin.gw.py")
    source = """from greenware import Asset, block, box, drop, show_from

PARAMS = {}


def build(p):
    a = Asset("standin")
    a.material("wood")
    a.parts(box(0.1, 0.1, 0.3), at=[(-0.45, 0, 0.15), (0.45, 0, 0.15)], group="posts", material="wood")
    a.levels(count=2, posts=block(1))
    return a
"""
    program.write_text(source, encoding="utf-8")
    refusal = three_ways("build", program=program.as_posix())["error"]
    assert "fills 20.0%" in refusal["message"] and "show_from(1)" in refusal["next"]
    repaired = source.replace(
        '    a.levels(count=2, posts=block(1))',
        '    a.part(box(0.1, 0.1, 0.3), at=(-0.45, 0, 0.15), group="proxy", material="wood")\n'
        '    a.levels(count=2, posts=drop(1), proxy=show_from(1))',
    )
    program.write_text(repaired, encoding="utf-8")
    built = three_ways("build", program=program.as_posix())
    assert built.get("asset") == "standin", built
    assert (Path(built["bundle"]) / "standin.1.glb").is_file()


def test_worked_two_line_deck_has_identical_near_and_far_files_three_ways(workspace):
    docs = read_skill("greenware-author-asset", "references/construction-techniques.md")
    code = next(block for block in docs.split("```") if 'Asset("board_deck")' in block)
    program = Path("programs/board_deck.gw.py")
    program.write_text(code.removeprefix("python\n"), encoding="utf-8")
    digests = []
    for route in (sdk, cli, mcp):
        built = route("build", program=program.as_posix(), out=route.__name__)
        assert built.get("asset") == "board_deck", built
        folder = Path(built["bundle"])
        digests.append(tuple(hashlib.sha256((folder / name).read_bytes()).hexdigest()
                             for name in ("board_deck.glb", "board_deck.1.glb")))
    assert len(set(digests)) == 1
    assert three_ways("check", bundle=built["bundle"])["ok"]