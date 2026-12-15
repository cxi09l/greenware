"""Blender-only part of the save and reopen test, in a disposable project."""
import json
from math import floor
from pathlib import Path
import sys

import bpy
from mathutils import Matrix

source, stage = sys.argv[sys.argv.index("--") + 1:]
req = json.loads(Path(source).read_text(encoding="utf-8"))
sys.path.insert(0, req["addon"])
from greenware_blender import importer, rig_update
from greenware_blender.performance import actions, play

path = Path(source).with_name("motions.blend")


def rig(collection):
    found, = [ob for ob in collection.all_objects if ob.type == 'ARMATURE']
    return found


def check(arm, name, seconds, scene):
    frame = scene.frame_start + seconds * scene.render.fps / scene.render.fps_base
    scene.frame_set(floor(frame), subframe=frame - floor(frame))
    for key, expected in req["poses"][name][str(seconds)].items():
        pb = arm.pose.bones[key]
        actual = pb.matrix @ pb.bone.matrix_local.inverted()
        delta = actual - Matrix(expected)
        error = max(abs(x) for row in delta for x in row)
        assert error < 1.2e-5, (name, key, seconds, error, actual, expected)


def first_curve(action):
    if hasattr(action, "fcurves"):
        return action.fcurves[0]
    return action.layers[0].strips[0].channelbags[0].fcurves[0]


if stage == "receive":
    scene = bpy.context.scene
    scene.frame_start = 9
    scene.render.fps = 30
    scene.render.fps_base = 1.001
    coll = importer.import_bundle(req["original"])
    arm = rig(coll)
    assert arm.animation_data.action == actions(arm)["test"]
    assert arm["greenware_clip"]["frame_start"] == 9
    # Preserve an action renamed by the artist and an unrelated animation of the same old name.
    original = actions(arm)["settle"].name
    actions(arm)["settle"].name = "Morning"
    other = bpy.data.actions.new(original)
    other.use_fake_user = True
    group = importer.import_bundle(req["scene"])
    assert all(rig(c).animation_data.action is None for c in group.children)
    assert len(group.children) == 2
    arm["owner_note"] = "Morning"
    before = set(bpy.data.actions)
    old = json.loads(coll["greenware_sidecar"])
    incoming, = Path(req["incoming"]).glob("*.gw.json")
    revised = json.loads(incoming.read_text(encoding="utf-8"))
    try:
        rig_update._prepare(coll, old, {"original": str(Path(req["original"]) / "signal.gw.json"),
                                        "bundle": req["incoming"], "fingerprint": revised["fingerprint"]})
    except ValueError as exc:
        assert "animation" in str(exc).lower(), str(exc)
    else:
        raise AssertionError("Revising geometry would have silently kept an obsolete performance")
    assert set(bpy.data.actions) == before
    # A geometry-only replacement must retain all local takes, including a modified, inactive one.
    fc = first_curve(actions(arm)["test"])
    fc.keyframe_points[1].co.y = .314
    fc.update()
    play(arm, "signal_up")
    check(arm, "signal_up", .5, scene)
    widened = json.loads((Path(req["wider"]) / "signal.gw.json").read_text(encoding="utf-8"))
    assert old["fingerprint"] != widened["fingerprint"]
    receipt = rig_update.revise(coll, old, {
        "original": str(Path(req["original"]) / "signal.gw.json"), "bundle": req["wider"],
        "output_scene": str(path), "source_hash": "fixture", "generation": "revised",
        "fingerprint": widened["fingerprint"], "preview": False,
    })
    assert receipt["exact"] > 0 and receipt["affected"] == receipt["unmatched_original"] == 0
    assert json.loads(coll["greenware_sidecar"]) == widened
    assert set(bpy.data.actions) == before
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
else:
    bpy.ops.wm.open_mainfile(filepath=str(path))

scene = bpy.context.scene
arm, = [ob for ob in scene.objects if ob.get("owner_note") == "Morning"]
pair = [ob for ob in scene.objects if ob.type == 'ARMATURE' and ob != arm]
assert len(pair) == 2
assert set(actions(arm)) == {"test", "signal_up", "settle", "turn"}
assert actions(arm)["settle"].name == "Morning"
assert abs(first_curve(actions(arm)["test"]).keyframe_points[1].co.y - .314) < 1e-6
assert arm.animation_data.action == actions(arm)["signal_up"]
assert all(o.animation_data is None or o.animation_data.action is None for o in pair)
check(arm, "signal_up", .5, scene)
assert len({a for o in pair + [arm] for a in actions(o).values()}) == 10
for ob in pair:
    assert set(actions(ob)) == {"signal_up", "settle", "turn"}
for names in (("signal_up", "settle"), ("settle", "signal_up"), ("turn", "signal_up")):
    play(arm, names[0])
    play(pair[0], names[1])
    play(pair[1], names[0])
    for at in (0., .13, .5, .86, 1.2):
        check(arm, names[0], at, scene)
        check(pair[0], names[1], at, scene)
        check(pair[1], names[0], at, scene)
before = arm.animation_data.action
try:
    play(arm, "missing")
except ValueError:
    assert arm.animation_data.action == before
else:
    raise AssertionError("Expected an unknown clip refusal")
Path(source).with_name(stage + ".ok").write_text("ok", encoding="ascii")
