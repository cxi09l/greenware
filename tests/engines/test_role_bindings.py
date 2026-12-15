"""M1-12: a project maps a role to its own material, and every Greenware asset it imports draws that role with it.

One set of assets, materials and expectations (tests/test_role_bindings.py) in all five engines. Unity, Godot and
three.js run the same steps; Unreal and Blender, which already bound roles, run what their saved scenes must keep.
Each engine then reads the mapped asset back through the matrix's own receipt, with its picture."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pytest
from PIL import Image

from engines.common import keep
from greenware.bundle.read import read_bundle
from greenware.matrix.compare import ROLES_ASKED, compare
from greenware.matrix.engines import engine_path
from helpers.three_ways import every_route, sdk
from test_role_bindings import KIT, MAPPED, MATERIALS, built, check_steps, near, role_material_name, with_
from test_role_names import ROLES

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
IMPORTERS = ROOT / "importers"
NAMES = [[role_material_name(r, False), role_material_name(r, True)] for r in ROLES]
pytestmark = pytest.mark.engine


def check_receipt(receipt: dict, bound: dict, asset: str, ids: dict) -> None:
    """The receipt names each slot's own material as the engine knows it, and the matrix's checks repeat it."""
    want = {slot: ids[m] for slot, m in MAPPED[asset][0].items() if m}
    assert bound == want, bound
    for slot, m in MAPPED[asset][0].items():
        drawn = receipt["bound"][slot]  # Greenware's own may be one for each level
        assert [d["from"] for d in drawn] == ["project"] if m else {d["from"] for d in drawn} == {"greenware"}, (slot, drawn)


def check_picture(path: Path) -> None:
    """Each mapped material's colour is in the picture."""
    rgb = np.asarray(Image.open(path).convert("RGB"), dtype=int)
    r, g, b = np.moveaxis(rgb, 2, 0)
    seen = {"metal": (b > r + 40) & (b > g + 40), "bark": (r > g + 40) & (r > b + 60) & (g > b),
            "leaf_TwoSided": (r > g + 40) & (b > g + 40), "leaf_TwoSided_OneSided": (r > b + 60) & (g > b + 60)}
    counts = {name: int(mask.sum()) for name, mask in seen.items()}
    assert min(counts.values()) > 100, (path, counts)


def listed(ids: dict) -> dict:
    """The project's list, as the engine names each material: every one but `other` and `other_metal`."""
    return {name: i for name, i in ids.items() if not name.startswith("other")}


def through_matrix(engine: str, bundle: Path, ids: dict) -> None:
    """The matrix's own receipt and picture, with the project's materials bound, and the list it was given asked of
    it. Godot's, the quickest, goes through the SDK, the CLI and MCP, which must agree."""
    with pytest.MonkeyPatch.context() as env:
        env.setenv(ROLES_ASKED, json.dumps(listed(ids)))
        result = (every_route if engine == "godot" else sdk)("matrix", bundle=str(bundle), engines=[engine])
    (report,) = result["engines"]
    assert report["ok"], (report["error"], report["mismatches"])
    receipt = json.loads(Path(report["receipt"]).read_bytes())
    check_receipt(receipt, report["checks"]["bound"], "kit", ids)
    keep("M1-12", {f"kit.{engine}.png": Path(report["picture"]), f"kit.{engine}.receipt.json": receipt})
    check_picture(Path(report["picture"]))


@pytest.mark.godot
def test_godot(workspace, monkeypatch):
    bundles = built(workspace)
    project = workspace / "godot"
    shutil.copytree(IMPORTERS / "greenware-godot", project)
    shutil.copy(HERE / "godot_roles.gd", project)
    (project / "project.godot").write_text('config_version=5\n\n[application]\nconfig/name="roles"\n', encoding="utf-8")
    args = workspace / "args.json"
    args.write_text(json.dumps({"bundles": {k: v.as_posix() for k, v in bundles.items()}, "materials": MATERIALS,
                                "roles": ROLES}))

    def run(phase: str) -> tuple[dict, str]:
        out = workspace / f"{phase}.json"
        p = subprocess.run([str(engine_path("godot")), "--headless", "--path", str(project), "--script",
                            "res://godot_roles.gd", "--", phase, str(args), str(out)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        log = p.stdout + p.stderr
        assert out.is_file() and "SCRIPT ERROR" not in log, log[-4000:]
        return json.loads(out.read_text(encoding="utf-8")), log

    steps, log = run("place")
    assert steps.pop("names") == NAMES
    assert steps.pop("on_the_mesh") == ["other", "other"]  # binding again keeps it
    said = [t for t in log.splitlines() if t.startswith("greenware:")]
    steps["said"] = [next(t for t in said if t.endswith("for ceramic: the asset's own plain ones are kept"))]
    check_steps(steps)
    assert any("metal (its material is missing)" in t for t in said), said

    importers = workspace / "importers"  # the matrix makes its project from greenware-godot: here, a project's own files
    shutil.copytree(IMPORTERS, importers)
    shutil.copytree(project / "materials", importers / "greenware-godot" / "materials")
    shutil.copy(project / "greenware_roles.tres", importers / "greenware-godot")
    monkeypatch.setenv("GREENWARE_IMPORTERS", str(importers))
    ids = {name: f"res://materials/{name}_{i}.tres" for i, name in enumerate(MATERIALS)}
    through_matrix("godot", bundles["kit"], ids)

    # The menu commands, in Godot's own editor: the list opened, and the open scene bound again and saved.
    run("map_other_metal")
    menu = project / "addons" / "roles_menu"
    menu.mkdir()
    shutil.copy(HERE / "godot_menu.gd", menu / "plugin.gd")
    (menu / "plugin.cfg").write_text('[plugin]\n\nname="roles_menu"\ndescription=""\nauthor=""\nversion=""\n'
                                     'script="plugin.gd"\n', encoding="utf-8")
    cfg = project / "project.godot"
    cfg.write_text(cfg.read_text(encoding="utf-8") + '\n[editor_plugins]\n\nenabled=PackedStringArray('
                   '"res://addons/greenware/plugin.cfg", "res://addons/roles_menu/plugin.cfg")\n', encoding="utf-8")
    p = subprocess.run([str(engine_path("godot")), "--headless", "--editor", "--quit-after", "3000", "--path", str(project)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    log = p.stdout + p.stderr
    # Headless Godot has no renderer to draw the saved scene's thumbnail with: saving reports this one error, from the
    # "Creating Thumbnail" stage, at the plugin's save_scene line. Only that is let through; any other error is not.
    line = next(i for i, t in enumerate((HERE / "godot_menu.gd").read_text(encoding="utf-8").splitlines(), 1)
                if "save_scene()" in t)
    thumbnail = re.compile(r'ERROR: Parameter "t" is null\.\n   at: texture_2d_get \(\./servers/rendering/dummy/storage/'
                           r'texture_storage\.h:\d+\)\n   GDScript backtrace \(most recent call first\):\n'
                           rf'       \[0\] _run \(res://addons/roles_menu/plugin\.gd:{line}\)\n')
    found = list(thumbnail.finditer(log))
    for m in found:  # the save's own stage named just before it, with no other error between
        stage = log.rfind("Creating Thumbnail", 0, m.start())
        assert stage >= 0 and "ERROR" not in log[stage:m.start()], log[-4000:]
    assert len(found) <= 1, log[-4000:]
    rest = thumbnail.sub("", log)
    assert "SCRIPT ERROR" not in rest and "plugin.gd" not in rest and (project / "menu.json").is_file(), log[-4000:]
    assert json.loads((project / "menu.json").read_text(encoding="utf-8")) == {
        "scene": "Placed", "saved": 0, "listed": "res://greenware_roles.tres"}
    after, _ = run("after_menu")
    metal = {"base": "other_metal", "flap": "other_metal", "plate": "other_metal"}
    assert {a: r["levels"] for a, r in after["after_menu"].items()} == {
        a: with_(r["levels"], **metal) for a, r in steps["saved"].items()}
    run("map_metal")
    shutil.rmtree(menu)

    (project / "materials" / "metal_0.tres").unlink()
    # Moved outside Godot's FileSystem panel, which would have changed the list and the scene to match.
    (project / "materials" / "bark_1.tres").rename(project / "bark_1.tres")
    again, log = run("reopen")
    saved = {a: r["levels"] for a, r in steps["saved"].items()}
    gone = {"base": None, "flap": None, "plate": None, "post": None, "post2": None}
    want = {a: with_(levels, **gone) for a, levels in saved.items()}
    want["kit"] = near(want["kit"], post="other")  # the project's own choice on the nearest level stays
    assert {a: r["levels"] for a, r in again["bound_again"].items()} == want
    assert again["bound_again"]["kit"]["unmapped"] == ["bark", "ceramic", "metal"]
    assert "bark (its material is missing), ceramic, metal (its material is missing)" in log, log


@pytest.mark.godot
def test_godot_instanced(workspace):
    """An asset saved as a scene of its own and placed in a level: a binding made from the level is refused, since the
    asset's scene holds its meshes; one made in the asset's own scene holds in the level through a save and a fresh
    process."""
    kit = built(workspace)["kit"]
    project = workspace / "godot"
    shutil.copytree(IMPORTERS / "greenware-godot", project)
    shutil.copy(HERE / "godot_instanced.gd", project)
    (project / "project.godot").write_text('config_version=5\n\n[application]\nconfig/name="roles"\n', encoding="utf-8")
    got, logs = {}, {}
    for phase in ("place", "from_level", "in_asset", "reopen", "split_place", "split_bind"):
        out = workspace / f"{phase}.json"
        p = subprocess.run([str(engine_path("godot")), "--headless", "--path", str(project), "--script",
                            "res://godot_instanced.gd", "--", phase, str(kit), str(out)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        logs[phase] = p.stdout + p.stderr
        assert out.is_file() and "SCRIPT ERROR" not in logs[phase], logs[phase][-4000:]
        got |= json.loads(out.read_text(encoding="utf-8"))
    assert got == {"placed": ["red", "red"], "from_level": ["red", "red"], "in_asset": ["blue"],
                   "reopened": ["blue", "blue"], "split_bind": ["blue"]}, got  # still the list it was saved with
    refused = ("greenware: kit0 is an instance of res://asset.tscn, which holds its meshes, so a binding made here "
               "would not be saved: open res://asset.tscn, bind there and save it")
    assert refused in logs["from_level"], logs["from_level"][-4000:]
    refused = ("greenware: kit draws with meshes saved in files of their own, such as res://mesh_0.res, which binding "
               "does not save: import its bundle again into the scene, which keeps the meshes in the scene, then bind "
               "and save it")
    assert refused in logs["split_bind"], logs["split_bind"][-4000:]


@pytest.mark.three
def test_three(workspace):
    from playwright.sync_api import sync_playwright

    from greenware.matrix.three import serve

    bundles = built(workspace)
    server, port = serve({"/repo/importers/": IMPORTERS, "/repo/node_modules/": ROOT / "node_modules",
                          "/repo/tests/engines/": HERE, "/out/": bundles["kit"].parent})
    base, colours = f"http://127.0.0.1:{port}", quote(json.dumps(MATERIALS))
    try:
        with sync_playwright() as p:
            headed = os.environ.get("GREENWARE_BROWSER_HEADED") == "1"
            page = p.chromium.launch(executable_path=str(engine_path("three")), headless=not headed,
                                     args=["--use-angle=default", "--enable-gpu"]).new_page()

            def load(url: str) -> dict:
                page.goto(base + url)
                page.wait_for_function("window.__greenware !== undefined", timeout=60000)
                r = page.evaluate("window.__greenware")
                assert "error" not in r, r
                return r

            steps = load(f"/repo/tests/engines/three_roles.html?bundles=/out/&colours={colours}")
            page_url = "/repo/importers/greenware-three/receipt.html?bundle=/out/kit/"
            roles = quote(f"/repo/tests/engines/three_roles_receipt.mjs?colours={colours}")
            read = load(f"{page_url}&sidecar=kit.gw.json&roles={roles}")
            plain = load(f"{page_url}&plain=kit.glb")["receipt"]
    finally:
        server.shutdown()
    check_steps(steps)
    receipt = {**read["receipt"], "plain": plain}
    ids = {name: f"project {name}" for name in MATERIALS}
    with pytest.MonkeyPatch.context() as env:
        env.setenv(ROLES_ASKED, json.dumps(listed(ids)))
        mismatches, checks = compare("three", receipt, read_bundle(bundles["kit"]))
    assert not mismatches, mismatches
    check_receipt(receipt, checks["bound"], "kit", ids)
    picture = workspace / "three.png"
    picture.write_bytes(base64.b64decode(read["picture"].split(",", 1)[1]))
    keep("M1-12", {"kit.three.png": picture, "kit.three.receipt.json": receipt})
    check_picture(picture)


@pytest.mark.unity
def test_unity(workspace, monkeypatch):
    from greenware.matrix.run import Runner, _unity_project

    bundles = built(workspace)
    # A project of this test's own, kept warm: never the matrix's, which a mapping would change for every other run.
    monkeypatch.setenv("GREENWARE_ENGINE_PROJECTS", str(ROOT / "out" / "role-projects"))
    exe = engine_path("unity")
    project = _unity_project(Runner("unity", workspace), exe, IMPORTERS)
    shutil.rmtree(project / "Assets")
    (project / "Assets" / "Editor").mkdir(parents=True)
    shutil.copy(HERE / "unity_roles.cs", project / "Assets" / "Editor" / "UnityRoles.cs")
    (workspace / "args.json").write_text(json.dumps({
        "bundles": {k: str(v) for k, v in bundles.items()}, "materials": MATERIALS, "roles": ROLES}))

    def run(phase: str) -> tuple[dict, str]:
        log, out = workspace / f"{phase}.log", workspace / f"{phase}.json"
        subprocess.run([str(exe), "-batchmode", "-projectPath", str(project), "-executeMethod", "UnityRoles.Run",
                        "-rolesPhase", phase, "-rolesOut", str(workspace), "-logFile", str(log)], timeout=1800)
        text = log.read_text(encoding="utf-8", errors="replace")
        assert out.is_file(), text[-4000:]
        steps = json.loads(out.read_text(encoding="utf-8"))
        assert "error" not in steps, steps["error"]
        return steps, text

    steps, log = run("place")
    ids = steps.pop("ids")
    assert steps.pop("names") == NAMES
    assert (steps.pop("roles_menu"), steps.pop("bind_menu")) == (True, True)  # the menu commands ran
    assert "greenware: upper was imported before Greenware kept which materials are its own" in log, log[-4000:]
    assert steps.pop("move") == ""  # Unity's MoveAsset answers with what went wrong
    said = [t.strip() for t in log.splitlines() if t.startswith("greenware: ")]
    steps["said"] = [next(t for t in said if t.endswith("for ceramic: the asset's own plain ones are kept"))]
    check_steps(steps)
    assert steps["moved"]["kit"] == {"levels": near(MAPPED["kit"], post="other"), "unmapped": ["ceramic"]}
    assert ids["bark"].startswith("Assets/Moved/bark_moved.mat ")
    assert any("metal (its material is missing)" in t for t in said), said

    through_matrix("unity", bundles["kit"], ids)

    for file in (project / "Assets" / "Materials").glob("metal_0.mat*"):
        file.unlink()
    again, log = run("reopen")
    saved = {a: r["levels"] for a, r in steps["saved"].items()}
    missing = {"base": "nothing", "flap": "nothing", "plate": "nothing"}
    assert {a: r["levels"] for a, r in again["reopened"].items()} == {a: with_(v, **missing) for a, v in saved.items()}
    gone = {"base": None, "flap": None, "plate": None}
    assert {a: r["levels"] for a, r in again["bound_again"].items()} == {a: with_(v, **gone) for a, v in saved.items()}
    assert again["bound_again"]["kit"]["unmapped"] == ["ceramic", "metal"]
    assert "metal (its material is missing)" in log


def revised(workspace: Path, bundles: dict) -> dict:
    """The same bundles, and the kit's next revision, whose base is wider."""
    program = workspace / "wider" / "kit.gw.py"
    program.parent.mkdir()
    program.write_text(KIT.replace("box(1.3, .3, .08)", "box(1.5, .3, .08)"), encoding="utf-8")
    out = sdk("build", program=str(program), out="wider/out", merge="group")
    return {**bundles, "wider": (workspace / out["bundle"]).resolve()}


def roles_env(workspace: Path, phase: str, bundles: dict, materials: dict) -> dict:
    return {**os.environ, "GREENWARE_ROLES": json.dumps({
        "phase": phase, "out": str(workspace / "roles"), "materials": materials,
        "bundles": {k: str(v) for k, v in bundles.items()}})}


@pytest.mark.blender
def test_blender(workspace):
    bundles = revised(workspace, built(workspace))

    def run(phase: str, *more: str) -> dict:
        p = subprocess.run([str(engine_path("blender")), "-b", "--factory-startup", "--python-exit-code", "1", "--python",
                            str(HERE / "blender_roles.py"), *more], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=300, env=roles_env(workspace, phase, bundles, MATERIALS))
        assert p.returncode == 0, (p.stdout + p.stderr)[-4000:]
        out = workspace / f"roles.{phase}.json"
        return json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {}

    place, reopen = run("place"), run("reopen")
    shared = {a: MAPPED[a] for a in ("kit", "cousin", "upper")}
    assert place["shared"] == shared
    assert place["width"] == 1.5
    assert place["imported_again"] == {**shared, "kit": near(shared["kit"], post="other")} == reopen["reopened"]

    run("materials", "--python", str(IMPORTERS / "greenware-blender" / "receipt.py"), "--", str(bundles["kit"]), str(workspace))
    receipt = json.loads((workspace / "receipt.json").read_bytes())
    with pytest.MonkeyPatch.context() as env:
        env.setenv(ROLES_ASKED, json.dumps(listed({name: name for name in MATERIALS})))
        mismatches, checks = compare("blender", receipt, read_bundle(bundles["kit"]))
    assert not mismatches, mismatches
    check_receipt(receipt, checks["bound"], "kit", {name: checks["bound"].get(slot) for slot, name in MAPPED["kit"][0].items()})
    assert {slot: i.split(" #")[0] for slot, i in checks["bound"].items()} == {k: v for k, v in MAPPED["kit"][0].items() if v}
    assert len(set(checks["bound"].values())) == 4  # two slots of one role, one material
    keep("M1-12", {"kit.blender.png": workspace / "picture.png", "kit.blender.receipt.json": receipt})
    check_picture(workspace / "picture.png")


@pytest.mark.unreal
def test_unreal(workspace, monkeypatch):
    from greenware.matrix.run import UPROJECT

    bundles = revised(workspace, built(workspace))
    # A project of this test's own, never the matrix's: the matrix then finds it by the same name, under this folder.
    monkeypatch.setenv("GREENWARE_ENGINE_PROJECTS", str(workspace / "projects"))
    project = workspace / "projects" / "unreal-matrix" / "GreenwareMatrix.uproject"
    (project.parent / "Content").mkdir(parents=True)
    project.write_text(json.dumps(UPROJECT), encoding="utf-8")
    # Unreal's names ignore case: `Leaf` and `leaf` are one, which its importer refuses (test_unreal_role_names.py).
    materials = {k: v for k, v in MATERIALS.items() if k != "Leaf"}

    def run(phase: str) -> dict:
        p = subprocess.run([str(engine_path("unreal")), str(project), f"-ExecutePythonScript={HERE / 'unreal_roles.py'}",
                            "-RenderOffScreen", "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout",
                            "-FullStdOutLogOutput"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=900, env=roles_env(workspace, phase, bundles, materials))
        out = workspace / f"roles.{phase}.json"
        assert out.is_file(), p.stdout[-4000:]
        report = json.loads(out.read_text(encoding="utf-8"))
        assert "error" not in report, report["error"]
        return report

    place, reopen = run("place"), run("reopen")
    assert place["pid"] != reopen["pid"]
    shared = {a: MAPPED[a][0] for a in ("kit", "cousin")}
    assert place["shared"] == shared
    assert place["width"] == 150
    want = {"kit": {**shared["kit"], "post": "other"}, "cousin": {**shared["cousin"], "bush": "other"}}
    assert place["imported_again"] == want == reopen["reopened"]
    through_matrix("unreal", bundles["kit"], {name: f"/Game/Greenware/Roles/MI_{name}.MI_{name}" for name in materials})

    # A deleted instance leaves its slots empty; the next import gives them Greenware's own again.
    reopen = run("delete")
    empty = {"kit": {**want["kit"], "base": "nothing", "flap": "nothing"}, "cousin": {**want["cousin"], "plate": "nothing"}}
    assert reopen["emptied"] == empty
    plain = {"kit": {**want["kit"], "base": None, "flap": None}, "cousin": {**want["cousin"], "plate": None}}
    assert reopen["deleted"] == plain


@pytest.mark.unreal
def test_unreal_ordinary_matrix_after_roles(workspace):
    """After the role tests, which keep their project materials in projects of their own, the matrix's own Unreal
    project holds none of a project's: an ordinary run of an asset with standard roles, given no list, draws each with
    Greenware's own role instance."""
    kit = built(workspace)["kit"]
    (report,) = sdk("matrix", bundle=str(kit), engines=["unreal"])["engines"]
    assert report["ok"], (report["error"], report["mismatches"])
    receipt = json.loads(Path(report["receipt"]).read_bytes())
    assert receipt["role_list"] == {}, receipt["role_list"]
    assert {slot: [d["from"] for d in drawn] for slot, drawn in receipt["bound"].items()} == {
        slot: ["greenware"] for slot in MAPPED["kit"][0]}
