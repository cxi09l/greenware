"""M1-12: a project's own materials, bound by role, in every target: what needs no engine.

The same steps run in each engine (tests/engines/test_role_bindings.py); the assets, the mapping and what must come
out are here, shared. three.js's importer also runs under Node, so its binding is tested here too."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from greenware.bundle.read import read_bundle
from greenware.matrix.compare import compare_bound
from helpers.three_ways import sdk
from test_role_names import ROLES

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "importers" / "shared"))
from greenware_roles import role_material_name  # noqa: E402

KIT = """from greenware import Asset, box, drop, hinge, ribbon


def build(p):
    a = Asset("kit")
    base = a.part(box(1.3, .3, .08), group="base", material="metal")
    a.part(box(.12, .12, .5), group="post", material="bark", at=(-.5, 0, .29))
    a.part(box(.12, .12, .5), group="post2", material="bark", at=(-.2, 0, .29))
    a.part(ribbon(.5, .16), group="blade", material="leaf", at=(.05, 0, .04))
    a.part(box(.16, .16, .16), group="lump", material="leaf_TwoSided", at=(.25, 0, .12))
    a.part(box(.16, .16, .16), group="knob", material="ceramic", at=(.5, 0, .12))
    a.part(box(.3, .02, .16, at=(0, 0, .08)), group="flap", material="metal", on=base, at=(.4, -.14, .04),
           moves=hinge("x", angle=(0, 90)))
    a.levels(count=2, post2=drop(from_level=1))
    return a
"""
COUSIN = """from greenware import Asset, box


def build(p):
    a = Asset("cousin")
    a.part(box(.4, .4, .1), group="plate", material="metal")
    a.part(box(.2, .2, .2), group="bush", material="leaf", at=(0, 0, .15))
    return a
"""
UPPER = """from greenware import Asset, box


def build(p):
    a = Asset("upper")
    a.part(box(.2, .2, .2), group="cube", material="Leaf")
    return a
"""
PROGRAMS = {"kit": KIT, "cousin": COUSIN, "upper": UPPER}
# The project's materials by the role each is mapped to, as linear colours. The last two are mapped to nothing.
MATERIALS = {"metal": (0.02, 0.08, 0.8), "bark": (0.8, 0.2, 0.01), "leaf": (0.05, 0.5, 0.05), "Leaf": (0.7, 0.02, 0.02),
             "leaf_TwoSided": (0.7, 0.02, 0.6), "leaf_TwoSided_OneSided": (0.8, 0.7, 0.02), "cloth": (0.02, 0.5, 0.5),
             "other": (0.9, 0.9, 0.9), "other_metal": (0.01, 0.01, 0.01)}

# What each slot of each asset draws with once every role but `ceramic` (and the figure's `skin`) is mapped.
_KIT = {"base": "metal", "flap": "metal", "post": "bark", "post2": "bark", "blade": "leaf_TwoSided",
        "lump": "leaf_TwoSided_OneSided", "knob": None}
_FAR = {k: v for k, v in _KIT.items() if k != "post2"}
MAPPED = {"kit": [_KIT, _FAR], "cousin": [{"plate": "metal", "bush": "leaf"}], "upper": [{"cube": "Leaf"}],
          "figure": [{"cloth": "cloth", "skin": None}]}


def built(workspace: Path, *more: str) -> dict[str, Path]:
    """The assets' bundles, each slot named for its group."""
    for name, text in PROGRAMS.items():
        (workspace / "programs" / f"{name}.gw.py").write_text(text, encoding="utf-8")
    out = {name: sdk("build", program=f"programs/{name}.gw.py", merge="group") for name in PROGRAMS}
    out |= {name: sdk("build", program=f"programs/{name}.gw.py") for name in ("figure", *more)}
    return {name: (workspace / r["bundle"]).resolve() for name, r in out.items()}


def with_(levels: list, **changes) -> list:
    """The same levels, each slot named in `changes` drawing with that instead."""
    return [{k: changes.get(k, v) for k, v in level.items()} for level in levels]


def near(levels: list, **changes) -> list:
    """The same levels, with the changes in level 0 alone."""
    return [with_(levels[:1], **changes)[0], *levels[1:]]


PLAIN = [dict.fromkeys(level) for level in MAPPED["kit"]]


def check_steps(steps: dict) -> None:
    """What the steps must report in Unity, Godot and three.js alike."""
    kit, cousin, upper = MAPPED["kit"], MAPPED["cousin"], MAPPED["upper"]
    levels = {step: {a: r["levels"] for a, r in placed.items()} for step, placed in steps.items() if type(placed) is dict}
    unmapped = {step: {a: r["unmapped"] for a, r in placed.items()} for step, placed in steps.items() if type(placed) is dict}
    assert levels["nothing_mapped"] == {"kit": PLAIN}
    assert unmapped["nothing_mapped"]["kit"] == sorted(v or "ceramic" for v in set(_KIT.values()))
    assert levels["mapped_after"] == {"kit": kit}
    assert unmapped["mapped_after"] == {"kit": ["ceramic"]}
    assert levels["shared"] == {"kit": kit, "cousin": cousin, "upper": upper}
    assert unmapped["shared"] == {"kit": ["ceramic"], "cousin": [], "upper": []}
    chosen = near(kit, post="other")
    assert levels["chosen"] == levels["imported_again"] == {"kit": chosen}
    other = {"base": "other_metal", "flap": "other_metal"}
    changed = {"cousin": with_(cousin, plate="other_metal"), "upper": upper}
    assert levels["changed"] == {"kit": with_(chosen, **other), **changed}
    gone = {"base": None, "flap": None}
    assert levels["gone"] == {"kit": with_(chosen, **gone), "cousin": with_(cousin, plate=None), "upper": upper}
    assert unmapped["gone"] == {"kit": ["ceramic", "metal"], "cousin": ["metal"], "upper": []}
    assert levels["choice_cleared"] == {"kit": kit}
    assert levels["skinned"] == {"figure": MAPPED["figure"]}
    assert unmapped["skinned"] == {"figure": ["skin"]}
    (line,) = [t for t in steps["said"] if "ceramic" in t]
    assert "kit" in line and "greenware" in line, line


def test_the_threejs_importer_binds_a_projects_materials_by_role(workspace):
    from greenware.matrix.three import serve

    bundles = built(workspace)
    server, port = serve({"/": next(iter(bundles.values())).parent})
    script = (f"import {{ run }} from {json.dumps((ROOT / 'tests/engines/three_roles.mjs').as_uri())};\n"
              "const out = console.log;\n"
              f"out(JSON.stringify(await run('http://127.0.0.1:{port}/', {json.dumps(MATERIALS)})));")
    try:
        r = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", timeout=120)
    finally:
        server.shutdown()
    assert r.returncode == 0, r.stderr
    steps = json.loads(r.stdout)
    check_steps(steps)
    assert steps["said_without_roles"] == []  # no roles given: the project is not using them
    other = with_(MAPPED["kit"], base="other_metal", flap="other_metal")
    assert steps["loaded_back"] == {"kit": {"levels": other, "unmapped": ["ceramic"]}}
    assert steps["refused"] == "greenware: roles.metal is metal.png, not a three.js material"
    for step in ("changed", "gone"):  # a clone of a loaded asset is bound like the asset itself
        assert steps[step + "_copy"]["kit"]["levels"] == steps[step]["kit"]["levels"]


def test_threejs_names_roles_as_the_other_importers_do():
    module = (ROOT / "importers/greenware-three/index.js").as_uri()
    requests = [(r, s) for r in ROLES for s in (False, True)]
    script = (f"import {{ roleMaterialName }} from {json.dumps(module)};\n"
              f"console.log(JSON.stringify({json.dumps(requests)}.map(([r, s]) => roleMaterialName(r, s))));")
    r = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == [role_material_name(*q) for q in requests]


# --- the matrix tells a bound material from a look-alike ----------------------------------------------------


@pytest.fixture
def kit(workspace):
    return read_bundle(built(workspace)["kit"])


# The kit's project list, as Godot names its materials, and Greenware's own for each other slot.
LIST = {name: f"res://{name}.tres" for name in set(_KIT.values()) if name}


def own(slot: str) -> list:
    return [{"id": f"{slot} #1", "from": "greenware"}]


def bound(roles: dict | None = None, **changes) -> dict:
    """A Godot receipt's `bound` and `role_list` for the kit with `roles` listed: each slot on its listed material, or
    on Greenware's own."""
    roles = LIST if roles is None else roles
    table = {slot: [{"id": roles[m], "from": "project"}] if m in roles else own(slot) for slot, m in _KIT.items()}
    return {"bound": {**table, **changes}, "role_list": roles}


def test_a_receipt_that_names_every_bound_material_passes(kit):
    assert compare_bound(bound(), kit, "godot", LIST) == ([], {s: f"res://{m}.tres" for s, m in _KIT.items() if m})
    assert compare_bound(bound({}), kit, "godot") == ([], {})  # the ordinary matrix: nothing listed, nothing bound
    assert compare_bound({}, kit, "godot") == ([], {})  # a receipt from before M1-12, with no list asked of it
    assert compare_bound({}, kit, "godot", LIST)[0] == [
        "bound materials: missing from the receipt, with ['bark', 'leaf_TwoSided', 'leaf_TwoSided_OneSided', 'metal'] "
        "listed"]


def test_the_role_material_name_is_the_importers(kit):
    from greenware.matrix.compare import role_material_name as matrix_name

    assert [matrix_name(r, s) for r in ROLES for s in (False, True)] == [
        role_material_name(r, s) for r in ROLES for s in (False, True)]


MINE = {"id": "res://bark.tres", "from": "project"}
COPY = {"id": "res://bark (1).tres", "from": "project"}  # a look-alike, or a stale copy
LEAF = {"id": "res://leaf_TwoSided.tres", "from": "project"}


@pytest.mark.parametrize("receipt, roles, message", [
    # The ordinary matrix: no list, so any material that is not Greenware's own fails, whatever the receipt says.
    (bound({}, base=[{"id": "res://metal.tres", "from": "project"}]), None,
     "base draws with [{'id': 'res://metal.tres', 'from': 'project'}], but no material is listed for metal"),
    (bound({}, knob=[{"id": None, "from": "none"}]), None, "knob draws with [{'id': None, 'from': 'none'}], but no"),
    (bound({}, knob=[]), None, "knob draws with [], but no material is listed for ceramic"),
    # With a list, each listed slot draws with its role's material, by id, and nothing else.
    (bound(post=[COPY]), LIST, "post draws with [{'id': 'res://bark (1).tres', 'from': 'project'}], but its "
     "project's list gives 'res://bark.tres' for bark"),
    (bound(post=[LEAF]), LIST, "post draws with [{'id': 'res://leaf_TwoSided.tres'"),  # bark on the leaf material
    (bound(blade=[{"id": "res://leaf_TwoSided_OneSided.tres", "from": "project"}]), LIST,
     "blade draws with [{'id': 'res://leaf_TwoSided_OneSided.tres'"),  # a two-sided slot on the one-sided material
    (bound(post=own("post")), LIST, "post draws with [{'id': 'post #1', 'from': 'greenware'}], but its project's list"),
    (bound(post=[MINE, *own("post")]), LIST, "post draws with [{'id': 'res://bark.tres', 'from': 'project'}, {'id'"),
    (bound(post=[{**MINE, "from": "greenware"}]), LIST, "post draws with [{'id': 'res://bark.tres', 'from': 'greenware'"),
    ({**bound(), "role_list": {**LIST, "leaf_TwoSided": "res://leaf (1).tres"}}, LIST,
     "(the project holds 'res://leaf (1).tres')"),
    # An unlisted slot on a listed material is the project's, not Greenware's.
    (bound(knob=[{"id": "res://metal.tres", "from": "greenware"}]), LIST, "knob draws with [{'id': 'res://metal.tres'"),
    (bound(knob="ceramic"), LIST, "is not a list of materials for each slot"),
])
def test_a_wrong_binding_is_one_named_mismatch(kit, receipt, roles, message):
    mismatches, _ = compare_bound(receipt, kit, "godot", roles)
    assert len(mismatches) == 1 and message in mismatches[0] and mismatches[0].startswith("bound materials: "), mismatches


def test_a_receipt_that_calls_every_material_the_project_s_fails_with_no_list(kit):
    claimed = {slot: [{"id": f"{slot} #1", "from": "project"}] for slot in _KIT}
    mismatches, mine = compare_bound({"bound": claimed, "role_list": {}}, kit, "godot")
    assert (len(mismatches), mine) == (len(_KIT), {})


def test_each_engine_names_greenware_s_own_its_way(kit):
    """Unreal's own is the shared instance named for the role; Blender's id carries this session's own number, which
    the list leaves out."""
    unreal = {slot: [{"id": f"/Game/Greenware/Roles/MI_{m}.MI_{m}", "from": "greenware"}] for slot, m in _KIT.items()}
    unreal["knob"] = [{"id": "/Game/Greenware/Roles/MI_ceramic.MI_ceramic", "from": "greenware"}]
    assert compare_bound({"bound": unreal, "role_list": {}}, kit, "unreal") == ([], {})
    unreal["base"] = [{"id": "/Game/Elsewhere/MI_metal.MI_metal", "from": "greenware"}]
    assert compare_bound({"bound": unreal, "role_list": {}}, kit, "unreal")[0][0].startswith("bound materials: base ")
    blender = {slot: [{"id": f"{m} #7", "from": "project"}] if m else [{"id": "ceramic #3", "from": "greenware"}]
               for slot, m in _KIT.items()}
    names = {m: m for m in LIST}
    held = {m: f"{m} #7" for m in LIST}
    assert compare_bound({"bound": blender, "role_list": held}, kit, "blender", names)[0] == []
    blender["post"] = [{"id": "bark #8", "from": "project"}]  # another material of the same name
    assert compare_bound({"bound": blender, "role_list": held}, kit, "blender", names)[0][0].startswith(
        "bound materials: post ")


@pytest.mark.parametrize("engine, ids", [
    ("blender", {"base": "metal #3", "flap": "metal #3", "post": "bark #4", "post2": "bark.001 #9", "blade":
                 "leaf_TwoSided #5", "lump": "leaf_TwoSided_OneSided #6", "knob": "ceramic #7"}),
    ("godot", {slot: f"{slot} #-92233720" for slot in _KIT}),
    ("unity", {slot: f"{slot} #-560" for slot in _KIT}),
])
def test_greenware_s_own_is_the_one_for_its_slot(kit, engine, ids):
    """With no list, each slot draws Greenware's own material for its own role (Blender) or slot (Unity, Godot):
    a knob on Greenware's metal is not its own."""
    receipt = {"bound": {slot: [{"id": i, "from": "greenware"}] for slot, i in ids.items()}, "role_list": {}}
    assert compare_bound(receipt, kit, engine) == ([], {})
    receipt["bound"]["knob"] = [{"id": ids["base"], "from": "greenware"}]
    mismatches, _ = compare_bound(receipt, kit, engine)
    assert len(mismatches) == 1 and mismatches[0].startswith("bound materials: knob draws with"), mismatches


@pytest.mark.parametrize("text", ["{metal: res://metal.tres}", '["metal"]', '{"metal": 3}'])
def test_a_malformed_role_list_is_refused_with_what_to_do(monkeypatch, text):
    from greenware.errors import GreenwareError
    from greenware.matrix.compare import ROLES_ASKED, asked_roles

    monkeypatch.setenv(ROLES_ASKED, text)
    with pytest.raises(GreenwareError) as refused:
        asked_roles()
    assert refused.value.code == "BAD_ARGUMENT" and ROLES_ASKED in refused.value.message
    assert refused.value.next.startswith("set it to the list the project was given")


def test_a_bound_material_s_look_is_the_projects(kit, monkeypatch):
    """The sheet's slot is two-sided in the bundle. Proved to draw with its listed material, whose faces are the
    project's business, it is left out of the two-sided check; on any other, or with no list asked of the matrix, it
    is not."""
    from greenware.matrix.compare import ROLES_ASKED, compare

    def two_sided(receipt: dict) -> list:
        return [m for m in compare("godot", receipt, kit)[0] if m.startswith("two-sided")]

    monkeypatch.setenv(ROLES_ASKED, json.dumps(LIST))
    assert two_sided({**bound(), "two_sided": []}) == []
    assert len(two_sided({**bound(blade=own("blade")), "two_sided": []})) == 1
    assert len(two_sided({**bound(blade=[{"id": "res://leaf.tres", "from": "project"}]), "two_sided": []})) == 1
    monkeypatch.delenv(ROLES_ASKED)
    assert len(two_sided({**bound(), "two_sided": []})) == 1
