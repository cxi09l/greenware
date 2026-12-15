"""Unreal gives every role and sidedness its own role instance.

A two-sided `leaf` and a one-sided role named `leaf_TwoSided` were both bound to `MI_leaf_TwoSided`, so the second
import drew with the first one's sidedness. Unreal's names also ignore case, so `Leaf` and `leaf` met at `MI_leaf`.
Each scenario runs in its own new project, one fresh editor process per phase."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

import pytest

from greenware.matrix.engines import engine_path
from greenware.matrix.run import UPROJECT
from greenware.ops.build import build

from engines.common import keep

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.engine, pytest.mark.unreal]

PAIR = {
    # asset: (shape, role, draws both faces)
    "leafcard": ("ribbon(0.3, 0.08)", "leaf", True),
    "leafsolid": ("box(0.3, 0.2, 0.1)", "leaf_TwoSided", False),
    "upper": ("box(0.2, 0.2, 0.2)", "Leaf", False),
    "lower": ("box(0.2, 0.2, 0.2)", "leaf", False),
}
# One asset holding both `leaf` and `Leaf`, the second on a moving part, so the Blueprint path is tried too.
TWINS = """from greenware import Asset, box, hinge


def build(p):
    a = Asset('twins')
    body = a.part(box(0.4, 0.4, 0.4), group='body', material='leaf')
    a.part(box(0.2, 0.2, 0.1), group='lid', material='Leaf', on=body, at=(0, 0, 0.4), moves=hinge('x', angle=(0, 90)))
    return a
"""
WANT = {"leafcard": "MI_leaf_TwoSided", "leafsolid": "MI_leaf_TwoSided_OneSided"}


@pytest.fixture(scope="module")
def runs():
    base = ROOT / "out" / "review-roles"
    base.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="unreal-", dir=base))
    bundles = {}
    for asset, (shape, role, _) in PAIR.items():
        program = run / "programs" / asset / f"{asset}.gw.py"
        program.parent.mkdir(parents=True)
        program.write_text(f"from greenware import Asset, box, ribbon\n\n\ndef build(p):\n    a = Asset('{asset}')\n"
                           f"    a.part({shape}, group='g', material='{role}')\n    return a\n", encoding="utf-8")
        bundles[asset] = str(Path(build(str(program), out=str(run / "out")).bundle).resolve())
    program = run / "programs" / "twins" / "twins.gw.py"
    program.parent.mkdir(parents=True)
    program.write_text(TWINS, encoding="utf-8")
    bundles["twins"] = str(Path(build(str(program), out=str(run / "out")).bundle).resolve())
    return run, bundles


def _editor(run: Path, project: str, phase: str, steps: list) -> dict:
    folder = run / project
    uproject = folder / "RoleNames.uproject"
    if not uproject.exists():
        (folder / "Content").mkdir(parents=True)
        uproject.write_text(json.dumps(UPROJECT), encoding="utf-8")
    output, log = folder / f"{phase}.json", folder / f"{phase}.log"
    script = ROOT / "tests" / "engines" / "unreal_role_names.py"
    with log.open("w", encoding="utf-8") as stream:
        cmd = [str(engine_path("unreal")), str(uproject), f"-ExecutePythonScript={script}", "-RenderOffScreen",
               "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput"]
        proc = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, timeout=900,
                              env={**os.environ, "GREENWARE_ROLE_NAMES": json.dumps({"steps": steps,
                                                                                    "output": str(output)})})
    assert output.exists(), f"{project}/{phase}: editor exited {proc.returncode} without a receipt; see {log}"
    result = json.loads(output.read_text(encoding="utf-8"))
    assert "error" not in result and proc.returncode == 0, (result, log)
    return result


def _slot(report: dict, i: int, asset: str) -> dict:
    """The role instance the i-th mesh's one slot holds, checked against the sidedness the asset asked for."""
    _, role, both = PAIR[asset]
    slots = report["meshes"][i]["slots"]
    assert list(slots) == [role], slots
    assert slots[role]["two_sided"] is both, (asset, slots[role])
    return slots[role]


def _keep(name: str, record: dict) -> None:
    keep("review-roles", {name: record})


@pytest.mark.parametrize("order", [("leafcard", "leafsolid"), ("leafsolid", "leafcard")])
def test_each_role_and_sidedness_has_its_own_instance_through_a_reimport_and_a_reopen(runs, order):
    run, bundles = runs
    project = f"pair-{order[0]}-first"
    first = _editor(run, project, "import", [f"import:{bundles[a]}" for a in order])
    again = _editor(run, project, "reimport", [f"import:{bundles[a]}" for a in reversed(order)])
    reopen = _editor(run, project, "reopen", [f"read:{m['mesh']}" for m in first["meshes"]])
    assert len({first["pid"], again["pid"], reopen["pid"]}) == 3  # three cold editors
    for report, assets_ in ((first, order), (again, tuple(reversed(order))), (reopen, order)):
        for i, asset in enumerate(assets_):
            slot = _slot(report, i, asset)
            assert slot["name"] == WANT[asset] and slot["made_by_greenware"], (asset, slot)
            assert slot["role"] == PAIR[asset][1], slot
    assert sorted(first["roles"]) == sorted(reopen["roles"]) == sorted(WANT.values()), first["roles"]
    _keep(f"unreal-pair-{order[0]}-first.json", {"steps": [first, again, reopen]})


def test_a_projects_untagged_instance_binds_the_two_sided_leaf(runs):
    run, bundles = runs
    report = _editor(run, "project", "import", ["project:MI_leaf_TwoSided:two", f"import:{bundles['leafsolid']}",
                                                 f"import:{bundles['leafcard']}"])
    solid, card = _slot(report, 0, "leafsolid"), _slot(report, 1, "leafcard")
    assert solid["name"] == "MI_leaf_TwoSided_OneSided" and solid["made_by_greenware"], solid
    assert card["name"] == "MI_leaf_TwoSided" and not card["made_by_greenware"], card  # the project's, bound
    _keep("unreal-project.json", report)


def test_roles_that_differ_only_in_case_are_refused_not_shared(runs):
    """Unreal's names ignore case, so `Leaf` would be bound to `leaf`'s MI_leaf. The second import is refused,
    naming both roles, and the first keeps its own."""
    run, bundles = runs
    report = _editor(run, "case", "import", [f"import:{bundles['lower']}", f"try-import:{bundles['upper']}",
                                              "reread"])
    (refusal,) = report["refused"]
    assert refusal["bundle"] == "upper" and "'Leaf'" in refusal["message"] and "'leaf'" in refusal["message"], refusal
    assert len(report["meshes"]) == 2 and report["meshes"][0] == report["meshes"][1]
    assert _slot(report, 0, "lower")["name"] == "MI_leaf"
    assert list(report["roles"]) == ["MI_leaf"], report["roles"]
    _keep("unreal-case.json", report)


def test_one_asset_with_roles_that_differ_only_in_case_is_refused_before_anything_is_made(runs):
    """The advisor's catch on 5f43ab3: the check compared roles only with instances already in the project, so one
    bundle holding `leaf` and `Leaf` made MI_leaf and the body's mesh before refusing the lid's role."""
    run, bundles = runs
    report = _editor(run, "twins", "import", [f"try-import:{bundles['twins']}"])
    (refusal,) = report["refused"]
    assert "'leaf'" in refusal["message"] and "'Leaf'" in refusal["message"], refusal
    assert report["roles"] == {} and report["assets"] == [] and report["meshes"] == [], report
    _keep("unreal-twins.json", report)
