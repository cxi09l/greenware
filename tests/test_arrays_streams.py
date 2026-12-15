"""M0-14: many parts from arrays, one random stream per name, and a program that declares NumPy."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from greenware import Asset, box, ribbon, stem, streams
from greenware.bundle.read import read_bundle
from greenware.draw.merge import draw_level
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways

BUSH = "programs/bush.gw.py"


def parts_of(asset: Asset) -> list[dict]:
    return asset.to_record(source="", params={})["parts"]


def test_parts_gives_the_loops_record():
    n = 7
    along, around = np.linspace(0.3, 1.0, n), np.arange(n) * 137.5
    dry = np.random.default_rng(3).uniform(0.0, 0.2, n)
    by_array, by_loop = Asset("a"), Asset("a")
    for asset in (by_array, by_loop):
        asset.part(stem(1.2, 0.015), group="culm", material="bark")
    by_array.parts(ribbon(0.08, 0.04), group="leaf", material="leaf", on=by_array.part(
        stem(0.5, 0.01), group="culm", material="bark"), along=along, turn=around, values={"dry": dry})
    twig = by_loop.part(stem(0.5, 0.01), group="culm", material="bark")
    for i in range(n):
        by_loop.part(ribbon(0.08, 0.04), group="leaf", material="leaf", on=twig, along=float(along[i]),
                     turn=(0, 0, float(around[i])), values={"dry": float(dry[i])})
    assert parts_of(by_array) == parts_of(by_loop)
    assert parts_of(by_array)[2]["turn"] == [0.0, 0.0, 0.0] and parts_of(by_array)[3]["turn"] == [0.0, 0.0, 137.5]


def test_parts_takes_rows_and_one_for_all():
    asset, loop = Asset("a"), Asset("a")
    roots = [a.part(stem(1, 0.02), group="culm", material="bark", at=(x, 0, 0)) for a in (asset, loop)
             for x in (0, 1)]
    turns = np.array([[30, 0, 10], [45, 0, 20]])
    asset.parts(ribbon(0.1, 0.02), group="leaf", material="leaf", on=roots[:2], along=0.5, turn=turns,
                values={"dry": 0.1, "wear": [0.2, 0.3]})
    asset.parts(box(0.1, 0.1, 0.1), group="stone", material="stone", at=np.array([[0, 1, 0], [1, 1, 0]]),
                turn=[(0, 0, 90)])
    for root, turn, wear in zip(roots[2:], turns, (0.2, 0.3)):
        loop.part(ribbon(0.1, 0.02), group="leaf", material="leaf", on=root, along=0.5, turn=turn,
                  values={"dry": 0.1, "wear": wear})
    for at in ((0, 1, 0), (1, 1, 0)):
        loop.part(box(0.1, 0.1, 0.1), group="stone", material="stone", at=at, turn=(0, 0, 90))
    assert parts_of(asset) == parts_of(loop)


@pytest.mark.parametrize("kwargs, message", [
    ({"along": [0.1, 0.2], "turn": [1, 2, 3]}, "disagree on how many parts: along has 2, turn has 3"),
    ({"along": 0.5}, "needs at least one argument with an entry per part"),
    ({"along": [0.5, 1.5]}, "along must be from 0 to 1"),
    ({"along": [0.5], "turn": [[1, 2]]}, "n x 3"),
    ({"along": [0.5], "at": [1, 2]}, "one point"),
    ({"along": [0.5], "values": {"phase": 0.3}}, "works out itself"),
    ({"along": [0.5], "values": {"dry": [float("nan")]}}, "finite"),
])
def test_parts_refuses_what_does_not_line_up(kwargs, message):
    asset = Asset("a")
    root = asset.part(stem(1, 0.02), group="culm", material="bark")
    if "at" in kwargs:
        kwargs = {k: v for k, v in kwargs.items() if k != "along"}
        root = None
    with pytest.raises(ValueError, match=message.replace("(", r"\(")):
        asset.parts(ribbon(0.1, 0.02), group="leaf", material="leaf", on=root, **kwargs)
    assert len(parts_of(asset)) == 1  # a refused call adds no parts, not even the ones before the fault


def test_a_number_for_turn_turns_about_the_parents_axis():
    a, b = Asset("a"), Asset("a")
    a.part(box(1, 1, 1), group="g", material="m", turn=30)
    b.part(box(1, 1, 1), group="g", material="m", turn=(0, 0, 30))
    assert parts_of(a) == parts_of(b)
    a.part(box(1, 1, 1), group="g", material="m", turn=np.float32(12.5))
    assert parts_of(a)[1]["turn"] == [0.0, 0.0, 12.5]


def test_values_reach_every_vertex_the_part_draws():
    asset = Asset("a")
    asset.part(box(1, 1, 1), group="g", material="stone", values={"wear": 0.25})
    asset.part(box(1, 1, 1), group="g", material="stone", at=(2, 0, 0), values={"wear": 0.75, "dry": 0.1})
    record = PartsRecord.model_validate(asset.to_record(source="", params={}))
    (prim,) = draw_level(record).primitives
    part, wear, dry = (prim.mesh.values[k] for k in ("part", "wear", "dry"))
    assert np.all(wear[part == 0] == 0.25) and np.all(wear[part == 1] == 0.75)
    assert np.all(dry[part == 0] == 0.0) and np.all(dry[part == 1] == np.float64(0.1))
    with pytest.raises(ValueError, match="works out itself"):
        PartsRecord.model_validate({**asset.to_record(source="", params={}), "parts": [
            {**parts_of(asset)[0], "values": {"part": 2.0}}]})


def test_one_stream_per_name():
    a, b = streams(1901), streams(1901)
    assert a("branch") is a("branch")  # asking again continues the stream
    first = a("branch").uniform(1.2, 2.0, 5)
    assert np.array_equal(first, b("branch").uniform(1.2, 2.0, 5))
    b("leaf").uniform(size=1000)  # draws from another name move nothing here
    assert np.array_equal(a("branch").uniform(size=3), b("branch").uniform(size=3))
    assert not np.array_equal(streams(1901)("leaf").uniform(size=5), streams(1901)("branch").uniform(size=5))
    assert not np.array_equal(streams(1902)("leaf").uniform(size=5), streams(1901)("leaf").uniform(size=5))
    # Pinned, so a change of algorithm or NumPy's bit generator shows up as a test failure, not a quiet drift.
    assert float(streams(1901)("branch").uniform(1.2, 2.0)) == pytest.approx(PINNED_BRANCH, abs=0, rel=0)
    with pytest.raises(TypeError):
        streams(1.5)
    with pytest.raises(ValueError):
        streams(1)("")


PINNED_BRANCH = 1.9396928330089798  # streams(1901)("branch").uniform(1.2, 2.0), first recorded at M0-14


MALLOTUS = """from greenware import Asset, ribbon, stem, streams

PARAMS = {"seed": 1901, "branches": 4, "leaves": 3}


def build(p):
    asset = Asset("mallotus")
    pick = streams(p.seed)
    trunk = asset.part(stem(length=2.0, radius=0.06), group="culm", material="bark")
    for i in range(p.branches):
        branch = asset.part(stem(length=pick("branch").uniform(0.4, 0.8), radius=0.02), group="culm",
                            material="bark", on=trunk, along=0.4 + 0.5 * i / p.branches,
                            turn=(pick("branch").uniform(30, 60), 0, 90 * i))
        for j in range(p.leaves):
            asset.part(ribbon(length=0.2, width=0.1), group="leaf", material="leaf", on=branch,
                       along=0.4 + 0.6 * j / p.leaves, turn=(50, 0, 120 * j),
                       values={"dry": pick("leaf").uniform(0.0, 0.2)})
    return asset
"""


def test_adding_leaves_never_moves_the_branches(workspace):
    program = workspace / "programs" / "mallotus.gw.py"
    program.write_text(MALLOTUS, encoding="utf-8")
    culms = []
    for leaves in (3, 9):
        r = three_ways("build", program="programs/mallotus.gw.py", params={"leaves": leaves})
        record = json.loads((workspace / r["bundle"] / "mallotus.parts.json").read_text(encoding="utf-8"))
        culm = [{k: p.get(k) for k in ("shape", "along", "turn")} for p in record["parts"] if p["group"] == "culm"]
        assert sum(p["group"] == "leaf" for p in record["parts"]) == 4 * leaves
        culms.append(culm)
    assert culms[0] == culms[1]
    lengths = {c["shape"]["params"]["length"] for c in culms[0][1:]}
    assert len(lengths) == 4  # each branch drew its own length


def test_bush_declares_numpy_and_builds_alike_three_ways(workspace):
    r = three_ways("build", program=BUSH)
    assert r["parts"] == 401 and r["materials"] == ["bark", "leaf"]
    b = read_bundle(workspace / r["bundle"])
    assert set(b.sidecar["values"]) == {"dry", "part"}
    low, high = b.sidecar["values"]["dry"]["range"]
    assert 0.0 <= low < high <= 0.2
    recipe = json.loads(next((workspace / r["bundle"]).glob("*.recipe.json")).read_text(encoding="utf-8"))
    assert recipe["requirements"] == ["numpy"]


@pytest.mark.engine
def test_bush_lands_alike_in_all_five(workspace):
    """400 leaves from one parts() call, with dry beside phase in TEXCOORD_1 and part in TEXCOORD_2. The first
    test program to use a second value set, which Godot packs into CUSTOM0 as RG, not RGBA."""
    from engines.common import keep

    built = sdk("build", program=BUSH)
    result = sdk("matrix", bundle=built["bundle"], engines=["unreal", "unity", "godot", "blender", "three"])
    for e in result["engines"]:
        assert e["ok"], (e["engine"], e["mismatches"], e["error"])
        assert e["checks"]["unmatched"] == 0 and e["checks"]["facing"] == 1.0, e
    keep("M0-14", {"bush.matrix.json": result, "bush.matrix.png": Path(result["sheet"]),
                   "bush.build.json": built})
