"""M0-15: named values reach every engine at full precision.

Named values, the program's and Greenware's, live two to a set in TEXCOORD_1 to TEXCOORD_3, as floats; the
sidecar says where each lives and its range. COLOR_0 carries only real colour. Each engine's receipt is
compared, value by value at every corner, with the bundle, to 1e-6."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from greenware.bundle.read import read_bundle
from greenware.matrix.corners import Corners, bundle_corners, candidates, compare_values
from helpers.three_ways import sdk, three_ways

TAGGED = "programs/tagged.gw.py"
PROGRAMS = sorted(p.name for p in (Path(__file__).parent / "programs").glob("*.gw.py"))
LAYOUT_PLAIN = {"part": (1, "x"), "dry": (1, "y"), "gloss": (2, "x"), "mass": (2, "y")}
LAYOUT = {"phase": (1, "x"), "kind": (1, "y"), "part": (2, "x"), "dry": (2, "y"), "gloss": (3, "x"),
          "mass": (3, "y")}


def _windy_tagged(workspace) -> str:
    src = (workspace / "programs" / "tagged.gw.py").read_text(encoding="utf-8")
    src = src.replace('Asset("tagged")', 'Asset("tagged_wind")')
    src = src.replace("    return asset", '    asset.behaviour("wind")\n    return asset')
    path = workspace / "programs" / "tagged_wind.gw.py"
    path.write_text(src, encoding="utf-8")
    return "programs/tagged_wind.gw.py"


def stored(bundle, name: str) -> np.ndarray:
    """Every vertex's value of `name`, read from the GLBs where the sidecar says it lives, all levels."""
    where = bundle.sidecar["values"][name]
    ch = "xy".index(where["channel"])
    return np.concatenate([p.uv_sets[where["set"]][:, ch] for _, prims in bundle.levels for p in prims])


def test_values_live_two_to_a_set_as_floats_three_ways(workspace):
    # Plain tagged (no wind) keeps 4 values cleanly in TEXCOORD_1 and TEXCOORD_2.
    plain = sdk("build", program=TAGGED)
    bp = read_bundle(workspace / plain["bundle"])
    assert {n: (v["set"], v["channel"]) for n, v in bp.sidecar["values"].items()} == LAYOUT_PLAIN

    # Wind-declared tagged fills all 6 channels across TEXCOORD_1 to TEXCOORD_3.
    r = three_ways("build", program=_windy_tagged(workspace))
    assert r["parts"] == 26 and r["materials"] == ["bark", "leaf"]
    b = read_bundle(workspace / r["bundle"])
    side = b.sidecar["values"]
    assert {n: (v["set"], v["channel"]) for n, v in side.items()} == LAYOUT
    doc, prims = b.levels[0]
    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        assert sorted(k for k in attrs if k.startswith("TEXCOORD_")) == [f"TEXCOORD_{s}" for s in range(4)]
        for s in (1, 2, 3):
            acc = doc["accessors"][attrs[f"TEXCOORD_{s}"]]
            assert (acc["componentType"], acc["type"], acc.get("normalized", False)) == (5126, "VEC2", False)
    # Every vertex holds its part's value, as a float32, and a part that sets none holds 0.
    parts = json.loads((workspace / r["bundle"] / "tagged_wind.parts.json").read_text(encoding="utf-8"))["parts"]
    ids = np.rint(stored(b, "part")).astype(int)
    for name in ("dry", "gloss", "mass"):
        want = np.array([(parts[i].get("values") or {}).get(name, 0.0) for i in ids], dtype=np.float32)
        assert np.array_equal(stored(b, name), want), name
    leaf = np.array([parts[i]["group"] == "leaf" for i in ids])
    assert stored(b, "mass")[leaf].min() > 1200 and stored(b, "gloss")[leaf].max() < 0
    assert 0 < stored(b, "dry")[leaf].min() < stored(b, "dry")[leaf].max() < 0.2
    assert len(set(np.round(stored(b, "phase"), 6))) > 2  # beat varies smoothly across the asset


@pytest.mark.parametrize("program", ["tagged.gw.py", "bush.gw.py", "plant.gw.py", "box.gw.py"])
def test_each_range_covers_every_stored_vertex(workspace, program):
    """The range is what the GLBs hold, a part without the value storing 0: float32 rounding keeps the order,
    so the range's ends round to the stored extremes exactly."""
    b = read_bundle(workspace / sdk("build", program=f"programs/{program}")["bundle"])
    for name, where in b.sidecar["values"].items():
        lo, hi = where["range"]
        values = stored(b, name)
        assert (np.float32(lo), np.float32(hi)) == (values.min(), values.max()), (name, lo, hi)


def test_a_part_without_a_value_widens_the_range_to_zero(workspace):
    """The bush's stem sets no dryness and stores 0, so dry's range starts at 0, not at the driest leaf."""
    b = read_bundle(workspace / sdk("build", program="programs/bush.gw.py")["bundle"])
    dry = b.sidecar["values"]["dry"]
    assert dry["range"][0] == 0.0
    leaves = [p for p in b.levels[0][1] if p.material == "leaf"][0].uv_sets[dry["set"]][:, "xy".index(dry["channel"])]
    assert leaves.min() > 0.0


@pytest.mark.parametrize("program", PROGRAMS)
def test_color_0_carries_only_real_colour(workspace, program):
    """No program gives a colour yet, so no GLB carries COLOR_0: named values never go there."""
    b = read_bundle(workspace / sdk("build", program=f"programs/{program}")["bundle"])
    for doc, _ in b.levels:
        for prim in doc["meshes"][0]["primitives"]:
            assert not any(k.startswith("COLOR_") for k in prim["attributes"]), (program, prim["attributes"])


def test_too_many_values_are_refused_three_ways(workspace):
    """Six fit: in a wind-declared asset phase, kind and part leave three for the program; more are refused, by
    name of the limit."""
    (workspace / "programs" / "crowded.gw.py").write_text(
        "from greenware import Asset, ribbon, stem\n\n\n"
        "def build(p):\n"
        "    a = Asset('crowded')\n"
        "    s = a.part(stem(0.5, 0.01), group='culm', material='bark')\n"
        "    a.part(ribbon(0.1, 0.04), group='leaf', material='leaf', on=s, along=0.5,\n"
        "           values={'a': 1.0, 'b': 2.0, 'c': 3.0, 'd': 4.0})\n"
        "    a.behaviour('wind')\n"
        "    return a\n", encoding="utf-8")
    r = three_ways("build", program="programs/crowded.gw.py")
    assert r["error"]["code"] == "TOO_MANY_VALUES" and "TEXCOORD_1 to TEXCOORD_3" in r["error"]["message"]


KINDS_PROGRAM = """from greenware import Asset, box, ribbon, stem, tube


def build(p):
    a = Asset("kinds")
    s = a.part(stem(0.5, 0.01), group="culm", material="bark")
    a.part(tube(0.2, 0.005), group="twig", material="bark", on=s, along=0.4, turn=(50, 0, 0))
    a.part(ribbon(0.1, 0.04), group="leaf", material="leaf", on=s, along=0.7, turn=(60, 0, 90))
    a.part(box(0.2, 0.2, 0.1, at=(0.3, 0, 0.05)), group="pot", material="stone")
    a.behaviour("wind")
    return a
"""


def test_kind_is_one_table_in_every_asset_three_ways(workspace):
    """kind is 0 made, 1 stem (stems and tubes), 2 leaf (ribbons) at every vertex, the same in every asset; it
    is stored, as phase is, only when the asset declares behaviour('wind'). The sidecar names each number."""
    (workspace / "programs" / "kinds.gw.py").write_text(KINDS_PROGRAM, encoding="utf-8")
    r = three_ways("build", program="programs/kinds.gw.py")
    b = read_bundle(workspace / r["bundle"])
    kind = b.sidecar["values"]["kind"]
    assert kind["table"] == ["made", "stem", "leaf"] and kind["range"] == [0.0, 2.0]
    parts = json.loads((workspace / r["bundle"] / "kinds.parts.json").read_text(encoding="utf-8"))["parts"]
    ids = np.rint(stored(b, "part")).astype(int)
    assert set(ids) == {0, 1, 2, 3}
    want = {"box": 0, "stem": 1, "tube": 1, "ribbon": 2}
    expected = np.array([want[parts[i]["shape"]["kind"]] for i in ids], dtype=np.float32)
    assert np.array_equal(stored(b, "kind"), expected)
    for program in ("box.gw.py", "made.gw.py", "cabinet.gw.py", "character.gw.py", "figure.gw.py"):
        made = read_bundle(workspace / sdk("build", program=f"programs/{program}")["bundle"])
        assert not {"phase", "kind"} & set(made.sidecar.get("values", {})), program


def test_every_growing_kind_has_its_number():
    from greenware.bundle.values import KINDS
    from greenware.draw.growing import GROWING, KIND_OF

    assert set(KIND_OF) == set(GROWING) and {KINDS[v] for v in KIND_OF.values()} == {"stem", "leaf"}
    assert KINDS[0] == "made"


ROOM = {"wind": 3, "plain": 5}


def _room(name: str, kind: str, n: int) -> str:
    values = "{" + ", ".join(f"'{c}': {i + 1}.25" for i, c in enumerate("abcdef"[:n])) + "}"
    if kind == "wind":
        body = ("    s = a.part(stem(0.5, 0.01), group='culm', material='bark')\n"
                f"    a.part(ribbon(0.1, 0.04), group='leaf', material='leaf', on=s, along=0.5, values={values})\n"
                "    a.behaviour('wind')\n")
    else:
        body = f"    a.part(box(0.1, 0.1, 0.1), group='block', material='stone', values={values})\n"
    return f"from greenware import Asset, box, ribbon, stem\n\n\ndef build(p):\n    a = Asset('{name}')\n{body}    return a\n"


@pytest.mark.parametrize("kind", ROOM)
def test_the_programs_values_have_the_room_greenware_leaves_three_ways(workspace, kind):
    """Six places: a wind-declared asset's phase, kind and part leave three for the program; any other asset's
    part leaves five. One more is refused, by name of the limit."""
    for n in (ROOM[kind], ROOM[kind] + 1):
        name = f"{kind}{n}"
        (workspace / "programs" / f"{name}.gw.py").write_text(_room(name, kind, n), encoding="utf-8")
        r = three_ways("build", program=f"programs/{name}.gw.py")
        if n == ROOM[kind]:
            assert len(read_bundle(workspace / r["bundle"]).sidecar["values"]) == 6, r
        else:
            assert r["error"]["code"] == "TOO_MANY_VALUES", r


# The compare: a receipt is built from the bundle's own corners, then spoiled the way an engine might.

def _receipt(built: dict, corners: Corners) -> dict:
    return {"asset": built["asset"], "bounds": built["bounds"], "picture": "picture.png",
            "levels": [{"level": 0, "triangles": built["levels"][0]["triangles"], "materials": built["materials"]}],
            "corners": {"position": corners.position.tolist(), "normal": corners.normal.tolist(),
                        "uv": {str(k): a.tolist() for k, a in corners.uv.items()},
                        "material": corners.material.tolist()},
            "two_sided": ["leaf"]}


def _spoil(c: Corners, s: int, f) -> Corners:
    return Corners(c.position, c.normal, {**c.uv, s: f(c.uv[s].copy())}, c.material)


def _half(a):
    return a.astype(np.float16).astype(np.float64)


def _sixteen_bits(a):
    return np.round(a * 65535) / 65535


def _flipped_y(a):
    a[:, 1] = 1.0 - a[:, 1]
    return a


def _one_off(a):
    a[7, 1] += 2e-6
    return a


def _nan(a):
    a[3, 0] = np.nan
    return a


SPOILS = {
    "exact": (1, lambda a: a, []),
    "a 2e-6 slip at one corner": (2, _one_off, ["dry"]),
    "16-bit storage of set 1": (1, _sixteen_bits, ["phase"]),
    "a V flip left in set 2": (2, _flipped_y, ["dry"]),
    "channels swapped in set 2": (2, lambda a: a[:, ::-1].copy(), ["dry", "part"]),
    "half floats in set 3": (3, _half, ["gloss", "mass"]),
    "NaN at one corner": (3, _nan, ["gloss"]),
}


@pytest.mark.parametrize("spoil", SPOILS)
def test_the_matrix_finds_any_value_that_slipped(workspace, spoil):
    from greenware import matrix

    built = sdk("build", program=_windy_tagged(workspace))
    b = read_bundle(workspace / built["bundle"])
    s, f, off = SPOILS[spoil]
    receipt = _receipt(built, _spoil(bundle_corners(b), s, f))

    def readback(engine, bundle_dir, out):
        from helpers.stand_in import comparison, loaded

        out.mkdir(parents=True, exist_ok=True)
        return {**receipt, "loaded": loaded(bundle_dir), **comparison(engine, bundle_dir, out)}, 0.0

    with patch("greenware.matrix.run.run_engine", readback):
        (e,) = matrix(built["bundle"], ["blender"]).engines
    slipped = sorted(m.split(":")[0].removeprefix("value ") for m in e.mismatches if m.startswith("value "))
    assert slipped == off, e.mismatches
    assert e.ok == (not off)
    worst = e.checks["values_worst"]
    assert sorted(worst) == sorted(LAYOUT)
    if spoil == "exact":
        assert all(w == 0.0 for w in worst.values())
    if spoil == "NaN at one corner":
        assert worst["gloss"] is None


@pytest.mark.parametrize("damage", ["missing", "short", "ragged"])
def test_a_missing_or_malformed_value_set_is_a_mismatch(workspace, damage):
    from greenware import matrix

    built = sdk("build", program=_windy_tagged(workspace))
    receipt = _receipt(built, bundle_corners(read_bundle(workspace / built["bundle"])))
    uv = receipt["corners"]["uv"]
    if damage == "missing":
        del uv["3"]
    elif damage == "short":
        uv["3"] = uv["3"][:-1]
    else:
        uv["3"][5] = [1.0]

    def readback(engine, bundle_dir, out):
        from helpers.stand_in import loaded

        out.mkdir(parents=True, exist_ok=True)
        return {**receipt, "loaded": loaded(bundle_dir)}, 0.0  # as an importer reports it

    with patch("greenware.matrix.run.run_engine", readback):
        (e,) = matrix(built["bundle"], ["blender"]).engines
    assert not e.ok and e.error is None
    want = "UV set 3 is missing in the engine" if damage == "missing" else "UV set 3 has shape"
    assert any(m.startswith("value mass: " + want) for m in e.mismatches), e.mismatches


def test_touching_parts_pass_only_when_one_part_agrees_on_every_value():
    """Two parts can share a corner's place and normal with different values. A corner passes when one of
    them agrees on all values at once; a mix of the two parts' values does not."""
    place = np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]])
    up = np.array([[0.0, 0.0, 1.0], [0.0, 0.0, 1.0]])
    bundle = Corners(place, up, {1: np.array([[1.0, 0.25], [2.0, 0.75]])})
    values = {"part": {"set": 1, "channel": "x"}, "dry": {"set": 1, "channel": "y"}}
    for held, ok in (([2.0, 0.75], True), ([1.0, 0.25], True), ([1.0, 0.75], False)):
        engine = Corners(place[:1], up[:1], {1: np.array([held])})
        out, worst = compare_values(engine, bundle, candidates(engine, bundle), values)
        assert (not out) == ok, (held, out)


@pytest.mark.engine
def test_values_reach_all_five_at_full_precision(workspace):
    """The wind-declared tagged stalks through every engine: every named value at every level-0 corner within
    1e-6 of the bundle's, Godot's set 3 through the second half of its CUSTOM0 channel."""
    from engines.common import keep

    built = sdk("build", program=_windy_tagged(workspace))
    result = sdk("matrix", bundle=built["bundle"], engines=["unreal", "unity", "godot", "blender", "three"])
    for e in result["engines"]:
        assert e["ok"], (e["engine"], e["mismatches"], e["error"])
        assert e["checks"]["unmatched"] == 0 and e["checks"]["facing"] == 1.0, e
        worst = e["checks"]["values_worst"]
        assert sorted(worst) == sorted(LAYOUT) and all(w <= 1e-6 for w in worst.values()), (e["engine"], worst)
    keep("M0-15", {"tagged.matrix.json": result, "tagged.matrix.png": Path(result["sheet"]),
                   "tagged.build.json": built})
