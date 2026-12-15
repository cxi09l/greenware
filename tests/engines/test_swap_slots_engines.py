"""M1-51: swap slots on a shared skeleton, in each engine, through its importer.

Two kinds of test:
- the matrix: the skier (tests/fixtures/slots/skier.gw.py) through each engine's own receipt. Its skin check bends
  the body and both jackets through the test clip against the bundle's own pose, and its slot check
  (matrix/slots.py) finds each slot as its own skinned mesh, on the one skeleton, bound to the skin's bones, of the
  bundle's triangles, hidden alone and shown again on the placed asset;
- the placed copy: placed away from the origin, jacket_a shown and jacket_b hidden, the common armature at the test
  clip's combined pose. Each skinned object's name, slot, bones and posed vertices match Greenware's own pose, then
  again after saving the scene and reopening it in a new process, where the engine can. Each writes a receipt and
  a picture under out/evidence/M1-51/."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from engines.common import keep, through
from greenware.bundle.frame import from_gltf
from greenware.bundle.pose import posed
from greenware.bundle.read import read_bundle
from greenware.matrix.engines import engine_path
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "slots" / "skier.gw.py"
POLES = ROOT / "tests" / "fixtures" / "slots" / "skier_poles.gw.py"  # the skier with an attachment point at the hand
SKIER = "programs/skier.gw.py"
SCRIPTS = Path(__file__).resolve().parent
ENGINES = ("blender", "three", "godot", "unity", "unreal")
POSE_MM = 0.5


@pytest.fixture
def skier(workspace):
    shutil.copyfile(FIXTURE, workspace / SKIER)
    shutil.copyfile(POLES, workspace / "programs" / POLES.name)
    return workspace / SKIER


def figure_mask(picture: Path) -> tuple[np.ndarray, np.ndarray]:
    """The figure's pixels (apart from the background, read at two corners) and, of them, the jacket's orange."""
    from PIL import Image

    rgb = np.asarray(Image.open(picture).convert("RGB"), dtype=float)
    background = np.median(np.concatenate([rgb[:8, :8].reshape(-1, 3), rgb[-8:, -8:].reshape(-1, 3)]), axis=0)
    figure = np.abs(rgb - background).max(axis=2) > 18
    r, g, b = np.moveaxis(rgb, 2, 0)
    return figure, figure & (r > g + 50) & (r > b + 70)


def off_rest(rest_picture: Path, posed_picture: Path) -> float:
    """Of the posed picture's figure, not counting the jacket, the share outside the rest picture's figure (grown by
    two pixels): near nothing when the body was drawn at rest."""
    rest, _ = figure_mask(rest_picture)
    figure, orange = figure_mask(posed_picture)
    grown = rest.copy()
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            grown |= np.roll(np.roll(rest, dy, 0), dx, 1)
    body = figure & ~orange
    return float((body & ~grown).sum() / max(1, body.sum()))


OFF_REST = 0.10  # the combined pose bends the spine hard and swings the leg: well over a tenth of the body moves


@pytest.mark.parametrize("program", ["skier", "skier_poles"])
@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e)) for e in ENGINES])
def test_the_matrix_finds_each_slot_on_the_one_skeleton_in(skier, engine, program):
    report = through(engine, f"programs/{program}.gw.py", "M1-51")
    s, slots = report["checks"]["skin"], report["checks"]["slots"]
    assert s["places_covered"] == s["places"] and max(s["pose_worst_mm"].values()) <= POSE_MM, s
    # Each slot's own vertices, and the body's, against the bundle's pose through the test clip.
    worst = s["slots_pose_worst_mm"]
    assert set(worst) == {"body", "jacket_a", "jacket_b"} and all(w is not None and w <= POSE_MM
                                                                   for w in worst.values()), worst
    assert slots["slots"] == ["jacket_a", "jacket_b"] and slots["skeletons"] == 1, slots
    receipt = json.loads(Path(report["receipt"]).read_text(encoding="utf-8"))
    if program == "skier_poles":  # the attachment point arrives beside the slots
        text = json.dumps(receipt)
        assert '"socket_pole"' in text or '"pole"' in text, receipt.get("sockets")
    if engine in ("unity", "unreal") and program == "skier":  # their receipts also draw jacket_a alone, posed
        assert receipt["slots_picture"]["shown"] == ["jacket_a"] and receipt["slots_picture"]["hidden"] == ["jacket_b"]
        here = Path(report["receipt"]).parent
        share = off_rest(here / "picture.png", here / "slots.png")
        assert share >= OFF_REST, f"{engine}'s slots.png draws the body at rest ({share:.3f} of it off the rest figure)"
        keep("M1-51", {f"skier.{engine}.slots.png": here / "slots.png",
                       f"skier.{engine}.slots-check.json": {"off_rest_share": round(share, 4), "per_slot_mm": worst}})


def kept_work(engine: str) -> Path:
    """A fresh work folder under out/, kept after the run, so an engine's own log can be read when it fails."""
    work = ROOT / "out" / "m1-51-work" / engine
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    return work


def reference(bundle_dir: Path, at: float) -> dict:
    """Greenware's own answer for each skinned mesh, by slot (None: the asset's own), in the program's frame."""
    b = read_bundle(bundle_dir)
    out: dict = {}
    for p in b.levels[0][1]:
        rest, moved = from_gltf(np.asarray(p.positions, np.float64)), from_gltf(posed(p, b.skin, at))
        r, m = out.get(p.swap_slot, (np.zeros((0, 3)), np.zeros((0, 3))))
        out[p.swap_slot] = (np.concatenate([r, rest]), np.concatenate([m, moved]))
    return out


def worst_mm(rest, moved, want_rest, want_moved) -> float:
    """Each engine vertex found by its rest place among the bundle's (0.1 mm), then its posed place compared."""
    rest, moved = np.asarray(rest, np.float64), np.asarray(moved, np.float64)
    if rest.shape != moved.shape or not len(rest):
        return float("inf")
    d = np.linalg.norm(rest[:, None, :] - want_rest[None, :, :], axis=2)
    worst = 0.0
    for i, row in enumerate(d):
        near = np.flatnonzero(row <= 1e-4)
        if not len(near):
            return float("inf")
        worst = max(worst, float(np.linalg.norm(want_moved[near] - moved[i], axis=1).min()))
    return worst * 1000


def check_placed(bundle_dir: Path, got: dict, frame=lambda v: np.asarray(v, np.float64)) -> dict:
    """The placed copy's skinned objects against the bundle: names, bones, visibility and posed vertices."""
    ref = reference(bundle_dir, got["at"])
    bones = [b.name for b in read_bundle(bundle_dir).skin.bones]
    by_slot: dict = {}  # an engine may split one glTF mesh into an object for each material
    for o in got["objects"]:
        by_slot.setdefault(o["slot"], []).append(o)
    assert set(by_slot) == {None, "jacket_a", "jacket_b"}, list(by_slot)
    shown = {slot: {o["visible"] for o in objs} for slot, objs in by_slot.items()}
    assert shown == {None: {True}, "jacket_a": {True}, "jacket_b": {False}}, shown
    assert len({json.dumps(x["skeleton"]) for x in got["objects"]}) == 1
    out = {}
    for slot, objs in by_slot.items():
        for o in objs:
            assert sorted(o["joints"]) == sorted(bones), (slot, o["joints"])
        rest = [v for o in objs for v in o["rest"]]
        moved = [v for o in objs for v in o["posed"]]
        apart = np.linalg.norm(frame(rest)[:, None, :] - ref[slot][0][None, :, :], axis=2).min(axis=0)
        assert (apart <= 1e-4).all(), (slot, "bundle vertices with no engine vertex at rest", int((apart > 1e-4).sum()))
        w = worst_mm(frame(rest), frame(moved), *ref[slot])
        assert w <= POSE_MM, (slot, w)
        out[slot or "body"] = {"objects": [o["object"] for o in objs], "vertices": len(rest),
                               "pose_worst_mm": round(w, 4), "visible": objs[0]["visible"]}
    return out


def same_after_reopening(place: dict, reopen: dict) -> None:
    assert place["pid"] != reopen["pid"]
    for a, b in zip(place["objects"], reopen["objects"], strict=True):
        for key in ("object", "slot", "mesh", "visible", "skeleton", "joints"):
            assert a.get(key) == b.get(key), (key, a.get(key), b.get(key))
        assert np.abs(np.asarray(a["posed"]) - np.asarray(b["posed"])).max() <= 1e-6, a["object"]


@pytest.mark.blender
def test_blender_shows_one_jacket_on_the_placed_skier_and_keeps_it_after_reopening(skier, tmp_path):
    built = sdk("build", program=SKIER)
    assert "error" not in built, built
    bundle = Path(built["bundle"]).resolve()
    work = kept_work("blender")
    results = {}
    for phase in ("place", "reopen"):
        command = [str(engine_path("blender")), "-b", "--factory-startup", "--python-exit-code", "1", "--python",
                   str(SCRIPTS / "blender_swap_slots.py"), "--", phase, str(bundle), str(work)]
        with (work / f"{phase}.log").open("w", encoding="utf-8") as log:
            done = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, timeout=900, env=dict(os.environ))
        assert done.returncode == 0 and (work / f"{phase}.json").is_file(), (phase, work / f"{phase}.log")
        results[phase] = json.loads((work / f"{phase}.json").read_text(encoding="utf-8"))
    place, reopen = results["place"], results["reopen"]
    assert place["placed"] == reopen["placed"] == [0.75, -0.25, 0.0]
    checked = {phase: check_placed(bundle, r) for phase, r in results.items()}
    same_after_reopening(place, reopen)
    keep("M1-51", {
        "skier.blender.placed.png": work / "place.png", "skier.blender.reopened.png": work / "reopen.png",
        "skier.blender.slots.json": {"engine": place["engine"], "fingerprint": built["fingerprint"],
                                     "at_s": place["at"], "armature": place["armature"], "checked": checked,
                                     "show_hide": "object.hide_viewport and object.hide_render"},
    })


@pytest.mark.three
def test_three_shows_one_jacket_on_the_placed_skier_and_keeps_it_after_reopening(skier, tmp_path):
    """three.js saves a scene as Object3D.toJSON and reopens it with ObjectLoader, in a fresh page."""
    import base64

    from greenware.matrix.three import _load, _playwright, serve

    built = sdk("build", program=SKIER)
    assert "error" not in built, built
    bundle = Path(built["bundle"]).resolve()
    at = json.loads((bundle / "skier.gw.json").read_text(encoding="utf-8"))["skeleton"]["clip"]["samples_s"][-1]
    work = tmp_path / "three"
    work.mkdir()
    revision = sdk("build", program=SKIER, params={"height": 1.1}, out="out_revised")
    assert revision["fingerprint"] != built["fingerprint"]
    server, port = serve({"/new/": Path(revision["bundle"]).resolve(),
                          "/repo/importers/": ROOT / "importers", "/repo/node_modules/": ROOT / "node_modules",
                          "/repo/tests/engines/": SCRIPTS, "/bundle/": bundle, "/work/": work})
    page_url = f"http://127.0.0.1:{port}/repo/tests/engines/three_swap_slots.html?at={at}"
    results, log = {}, []
    try:
        with _playwright()() as p:
            headed = os.environ.get("GREENWARE_BROWSER_HEADED") == "1"
            browser = p.chromium.launch(executable_path=str(engine_path("three")), headless=not headed,
                                        args=["--use-angle=default", "--enable-gpu"])
            for phase in ("place", "reopen"):
                page = browser.new_page(viewport={"width": 512, "height": 512})
                page.on("pageerror", lambda e: log.append(str(e)))
                query = (f"&phase=place&bundle=/bundle/&sidecar=skier.gw.json" if phase == "place"
                         else "&phase=reopen&saved=/work/skier.three.json")
                got = _load(page, page_url + query)
                (work / f"{phase}.png").write_bytes(base64.b64decode(got["picture"].split(",", 1)[1]))
                if phase == "place":
                    (work / "skier.three.json").write_text(got["saved"], encoding="utf-8")
                results[phase] = {**got["result"], "pid": phase, "engine": "three.js"}
                page.close()
            version = browser.version
            browser.close()
    finally:
        server.shutdown()
    assert not log, log
    place, reopen = results["place"], results["reopen"]
    assert reopen["revision"] == revision["fingerprint"]
    checked = {phase: check_placed(bundle, r, frame=from_gltf) for phase, r in results.items()}
    for a, b in zip(place["objects"], reopen["objects"], strict=True):
        for key in ("object", "slot", "visible", "joints"):
            assert a[key] == b[key], (key, a[key], b[key])
        assert np.abs(np.asarray(a["posed"]) - np.asarray(b["posed"])).max() <= 1e-6, a["object"]
    assert place["placed"] == reopen["placed"]
    keep("M1-51", {
        "skier.three.placed.png": work / "place.png", "skier.three.reopened.png": work / "reopen.png",
        "skier.three.slots.json": {"engine": f"three.js in Chrome {version}", "fingerprint": built["fingerprint"],
                                   "at_s": at, "checked": checked, "saved_as": "Object3D.toJSON, read by ObjectLoader",
                                   "show_hide": "object.visible on the slot's object"},
    })


@pytest.mark.godot
def test_godot_shows_one_jacket_on_the_placed_skier_and_keeps_it_after_reopening(skier, tmp_path):
    """Godot saves the placed copy as a .tscn (PackedScene) and reopens it in a new process."""
    built = sdk("build", program=SKIER)
    assert "error" not in built, built
    bundle = Path(built["bundle"]).resolve()
    at = json.loads((bundle / "skier.gw.json").read_text(encoding="utf-8"))["skeleton"]["clip"]["samples_s"][-1]
    project = tmp_path / "godot"
    shutil.copytree(ROOT / "importers" / "greenware-godot", project)
    shutil.copyfile(SCRIPTS / "godot_swap_slots.gd", project / "godot_swap_slots.gd")
    (project / "project.godot").write_text(
        'config_version=5\n\n[application]\nconfig/name="swap-slots"\n\n'
        '[display]\nwindow/size/viewport_width=512\nwindow/size/viewport_height=512\n', encoding="utf-8")
    work = kept_work("godot")
    results = {}
    for phase in ("place", "reopen"):
        command = [str(engine_path("godot")), "--path", str(project), "--position", "-4000,-4000", "--resolution",
                   "512x512", "--script", "res://godot_swap_slots.gd", "--", phase, str(bundle), str(work), str(at)]
        with (work / f"{phase}.log").open("w", encoding="utf-8") as log:
            done = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, timeout=600)
        assert done.returncode == 0 and (work / f"{phase}.json").is_file(), (phase, work / f"{phase}.log")
        results[phase] = json.loads((work / f"{phase}.json").read_text(encoding="utf-8"))
    place, reopen = results["place"], results["reopen"]
    assert place["placed"] == reopen["placed"]
    checked = {phase: check_placed(bundle, r, frame=from_gltf) for phase, r in results.items()}
    same_after_reopening(place, reopen)
    keep("M1-51", {
        "skier.godot.placed.png": work / "place.png", "skier.godot.reopened.png": work / "reopen.png",
        "skier.godot.slots.json": {"engine": place["engine"], "fingerprint": built["fingerprint"], "at_s": at,
                                   "checked": checked, "saved_as": "PackedScene .tscn",
                                   "show_hide": "the slot's MeshInstance3D.visible"},
    })


@pytest.mark.godot
def test_godot_reopens_both_sides_of_an_outfit_revision(skier, workspace):
    """A mixed revision with a fresh inventory and a damaged GLB both leave the working outfit alone."""
    import hashlib

    first = Path(sdk("build", program=SKIER)["bundle"]).resolve()
    second = Path(sdk("build", program=SKIER, params={"height":1.25}, out="taller")["bundle"]).resolve()
    damaged = shutil.copytree(second, workspace / "damaged")
    (damaged / "skier.glb").write_bytes(b"missing mesh")
    crossed = shutil.copytree(second, workspace / "crossed")
    new_mesh = Path(shutil.copyfile(first / "skier.glb", crossed / "skier.glb"))
    path = crossed / "skier.files.json"
    inventory = json.loads(path.read_bytes())
    inventory["files"]["skier.glb"] = hashlib.sha256(new_mesh.read_bytes()).hexdigest()
    path.write_text(json.dumps(inventory), encoding="utf-8")
    project = shutil.copytree(ROOT / "importers/greenware-godot",workspace / "outfit")
    shutil.copyfile(SCRIPTS / "outfit_revision.gd",project / "outfit_revision.gd")
    (project / "project.godot").write_text('config_version=5\n\n[application]\nconfig/name="outfit"\n')
    for phase in ("place","old","revise","new"):
        p = subprocess.run([str(engine_path("godot")), "--headless","--path",str(project),"--script",
                            "res://outfit_revision.gd", "--", phase, str(first), str(damaged), str(crossed), str(second)],
                           capture_output=True, text=True, timeout=90)
        log = p.stdout + p.stderr
        assert p.returncode == 0 and "SCRIPT ERROR" not in log, log
        if phase == "revise":
            assert log.count("BAD_BUNDLE: skier.glb") == 2, log
    results = {v:json.loads((project / (v+".json")).read_bytes()) for v in ("old","new")}
    for name, source in (("old",first),("new",second)):
        data = results[name]
        assert data["revision"] == json.loads((source / "skier.gw.json").read_bytes())["fingerprint"]
        assert data["position"] == pytest.approx([.6,2.35,-1.9]) and data["yaw"] == pytest.approx(.68)
        assert data["visible"] and data["both"] and data["paint"] == "3380ff"
        # Radius changes tessellation. Compare the actual bounds of each revised sleeve.
        coat, = (p for p in read_bundle(source).levels[0][1] if p.swap_slot == "jacket_a")
        assert data["vertices"] == len(coat.positions)
        assert data["size"] == pytest.approx(float(np.ptp(coat.positions[:,1])), abs=1.e-6)
        assert data["depth"] == pytest.approx(float(np.ptp(coat.positions[:,2])), abs=1.e-6)
    assert results["new"]["vertices"] > results["old"]["vertices"]
    assert results["new"]["depth"] == pytest.approx(results["old"]["depth"]*1.25, abs=1.e-6)
    keep("M1-51", {"godot.revision.json":results})


def program_frame(engine: str):
    from greenware.matrix.engines import FRAMES

    return FRAMES[engine].to_program


@pytest.mark.unity
def test_unity_shows_one_jacket_on_the_placed_skier_and_keeps_it_after_reopening(skier):
    """Unity places the imported skier in an empty scene, plays its Animation with SampleAnimation, hides jacket_b's
    GameObject, saves the scene and opens it again in a new process (tests/engines/unity_swap_slots.cs)."""
    from greenware.matrix.run import Runner, _unity_project, projects_dir
    from greenware.bundle.storage import path_lock

    built = sdk("build", program=SKIER)
    assert "error" not in built, built
    bundle = Path(built["bundle"]).resolve()
    at = json.loads((bundle / "skier.gw.json").read_text(encoding="utf-8"))["skeleton"]["clip"]["samples_s"][-1]
    exe = engine_path("unity")
    work = kept_work("unity")
    results = {}
    with path_lock(projects_dir() / "unity-matrix", "engine-project"):  # the matrix's warm project, borrowed
        project = _unity_project(Runner("unity", work), exe, ROOT / "importers")
        script = project / "Assets" / "Editor" / "UnitySwapSlots.cs"
        script.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SCRIPTS / "unity_swap_slots.cs", script)
        try:
            for phase in ("place", "reopen"):
                log = work / f"{phase}.log"
                subprocess.run([str(exe), "-batchmode", "-projectPath", str(project), "-executeMethod",
                                "UnitySwapSlots.Run", "-slotsPhase", phase, "-slotsBundle", str(bundle), "-slotsOut",
                                str(work), "-slotsAt", repr(float(at)), "-logFile", str(log)], timeout=1800)
                out = work / f"{phase}.json"
                assert out.is_file(), log.read_text(encoding="utf-8", errors="replace")[-4000:]
                results[phase] = json.loads(out.read_text(encoding="utf-8"))
                assert "error" not in results[phase], results[phase]["error"]
        finally:
            for leftover in (script, script.with_suffix(".cs.meta"), project / "Assets" / "SwapSlots.unity",
                             project / "Assets" / "SwapSlots.unity.meta"):
                leftover.unlink(missing_ok=True)
    place, reopen = results["place"], results["reopen"]
    assert place["placed"] == reopen["placed"] and np.allclose(program_frame("unity")([place["placed"]]),
                                                                [[0.75, -0.25, 0.0]], atol=1e-6)
    checked = {phase: check_placed(bundle, r, frame=program_frame("unity")) for phase, r in results.items()}
    same_after_reopening(place, reopen)
    keep("M1-51", {
        "skier.unity.placed.png": work / "place.png", "skier.unity.reopened.png": work / "reopen.png",
        "skier.unity.placed.json": {"engine": place["engine"], "fingerprint": built["fingerprint"], "at_s": at,
                                    "checked": checked, "saved_as": "a scene, Assets/SwapSlots.unity",
                                    "show_hide": "the slot's GameObject.SetActive"},
    })


@pytest.mark.unreal
def test_unreal_shows_one_jacket_on_the_placed_skier_and_keeps_it_after_reopening(skier):
    """Unreal places the skier as one actor whose swap-slot components follow the body's pose, hides jacket_b's
    component, saves the level and loads it in a new process; then imports a revised skier, which must leave the
    placed copy on its own character and say so (tests/engines/unreal_swap_slots.py)."""
    from greenware.matrix.run import UPROJECT
    from greenware.bundle.storage import path_lock
    from greenware.unreal_probe import install

    built = sdk("build", program=SKIER)
    revised = sdk("build", program=SKIER, params={"height": 1.1}, out="out_revised")
    assert "error" not in built and "error" not in revised, (built, revised)
    bundles = {"A": str(Path(built["bundle"]).resolve()), "B": str(Path(revised["bundle"]).resolve())}
    assert built["fingerprint"] != revised["fingerprint"]
    bundle = Path(bundles["A"])
    at = json.loads((bundle / "skier.gw.json").read_text(encoding="utf-8"))["skeleton"]["clip"]["samples_s"][-1]
    exe = engine_path("unreal")
    work = kept_work("unreal")
    results = {}
    # A map open at a failed save or reload cannot be removed via EditorAssetLibrary.
    # Keep the two processes together in a fresh project clear of the shared matrix project.
    project = work / "world"
    with path_lock(project, "engine-project"):
        (project / "Content").mkdir(parents=True, exist_ok=True)
        uproject = project / "GreenwareMatrix.uproject"
        if not uproject.is_file():
            uproject.write_text(json.dumps(UPROJECT, indent=2), encoding="utf-8")
        install(uproject, exe, None)
        for phase in ("place", "reopen"):
            output = work / f"{phase}.json"
            with (work / f"{phase}.log").open("w", encoding="utf-8") as log:
                subprocess.run([str(exe), str(uproject), f"-ExecutePythonScript={SCRIPTS / 'unreal_swap_slots.py'}",
                                "-unattended", "-nop4", "-nosplash",
                                "-EnablePlugins=EditorToolset,PhysicsToolsets,GreenwareSkinProbe",
                                "-RenderOffScreen", "-stdout", "-FullStdOutLogOutput"],
                               stdout=log, stderr=subprocess.STDOUT, timeout=1800,
                               env={**os.environ, "GREENWARE_SWAP_SLOTS": json.dumps(
                                   {"phase": phase, "bundles": bundles, "at": at, "output": str(output)})})
            assert output.is_file(), work / f"{phase}.log"
            results[phase] = json.loads(output.read_text(encoding="utf-8"))
            assert "error" not in results[phase], results[phase]["error"]
    place, reopen = results["place"], results["reopen"]
    assert place["placed"] == reopen["placed"] and np.allclose(program_frame("unreal")([place["placed"]]),
                                                                [[0.75, -0.25, 0.0]], atol=1e-6)
    body = next(o["object"] for o in place["objects"] if o["slot"] is None)
    assert place["unsaved_reuse"]
    for r in (place, reopen):  # one actor: each slot's component follows the body's
        assert r["original_leaders"] == {"jacket_a": True, "jacket_b": True}
        assert {o["slot"]: o["leader"] for o in r["objects"]} == {None: None, "jacket_a": body, "jacket_b": body}
    checked = {phase: check_placed(bundle, r, frame=program_frame("unreal")) for phase, r in results.items()}
    same_after_reopening(place, reopen)
    revise = reopen["revise"]
    first_folder = revise["placed_mesh"].rsplit("/", 1)[0]
    assert revise["placed_mesh_after"] == revise["placed_mesh"] and revise["first_folder_kept"], revise
    assert revise["revised_mesh"].rsplit("/", 1)[0] != first_folder, revise
    assert first_folder in revise["notice"] and "placed copies keep the earlier character" in revise["notice"], revise
    assert revise["again_mesh"] == revise["placed_mesh"] and "kept as it is" in revise["again_notice"], revise
    keep("M1-51", {
        "skier.unreal.placed.png": work / "place.png", "skier.unreal.reopened.png": work / "reopen.png",
        "skier.unreal.placed.json": {"engine": place["engine"], "fingerprint": built["fingerprint"], "at_s": at,
                                     "checked": checked, "saved_as": "a level, /Game/SwapSlotsTest/Placed",
                                     "show_hide": "the slot component's set_visibility", "revise": revise},
    })


@pytest.mark.blender
def test_blender_refuses_to_update_a_placed_slotted_skier_and_changes_nothing(skier, workspace):
    """Update placed asset does not update a skinned asset: a slotted one is refused first, with the step, and the
    file keeps every datablock (tests/engines/blender_saved_update.py's rig phases, on the skier)."""
    from engines.test_blender_saved_update import _blender
    from greenware.ops.build import build

    first = workspace / build(str(skier), out=str(workspace / "A")).bundle / "skier.gw.json"
    taller = workspace / build(str(skier), params={"height": 1.1}, out=str(workspace / "B")).bundle / "skier.gw.json"
    blend = workspace / "stage.blend"
    placed = _blender(workspace, "rig_place", blend, first)
    assert placed["rig"] == "skier_rig" and placed["followed_off"] < 1e-6, placed
    refused = _blender(workspace, "rig_update", blend, taller)
    assert "skinned asset" in refused["refusal"] and "swap slots" in refused["refusal"], refused
    assert "import the revision as a new asset" in refused["refusal"] and refused["same_ids"], refused
