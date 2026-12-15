"""Map Greenware's local glTF animation tracks to editable Blender Actions."""
import hashlib
import json
from math import acos, ceil, isfinite, radians, sin
from struct import pack, unpack

import bpy
from mathutils import Quaternion, Vector


def actions(arm):
    """Stable clip names on this armature, even if an artist renamed the Actions."""
    return {a["greenware_name"]: a for a in arm.get("greenware_actions", {}).values() if a}


def play(arm, name):
    """Select a local take. Leave the user's timeline, frame rate and other instances alone."""
    choices = actions(arm)
    if name not in choices:
        raise ValueError(f"Unknown animation {name!r}. Choose from {list(choices)}.")
    data = arm.animation_data_create()
    data.action = choices[name]
    if hasattr(data, "action_slot"):
        data.action_slot = data.action.slots[0]
    return data.action


def _quaternion(values):
    x, y, z, w = values
    q = Quaternion((w, x, y, z))
    if not isfinite(q.magnitude) or abs(q.magnitude - 1) > 1e-4:
        raise ValueError("Animation rotations must be finite unit quaternions")
    return q.normalized()


def _samples(node, path, times, values, turn):
    # The poses are absolute local transforms. Blender expects deltas in the bone's own rest frame.
    inverse = _quaternion(node["rotation"]).inverted()
    if path == "translation":
        origin = Vector(node["translation"])
        for t, value in zip(times, values, strict=True):
            yield t, turn @ (inverse @ (Vector(value) - origin))
        return
    def local(row):
        return (turn @ (inverse @ _quaternion(row)) @ turn.inverted()).normalized()

    previous = None
    for t, value in zip(times, values, strict=True):
        if previous is not None:
            # Choose the short arc in source space with double precision. A rest-frame turn in
            # Blender's float32 arithmetic can flip the sign near 180 degrees. Blender's own
            # slerp would then take the opposite arc, even if we had already resolved the sign.
            dot = sum(a * b for a, b in zip(previous, value, strict=True))
            if dot < 0.:
                value = tuple(-v for v in value)
            angle = acos(min(1., abs(dot)))
            steps = ceil(2 * angle / radians(4))
            # Blender interpolates quaternion components. Preserve the authored key times and
            # subdivide wide turns only, without baking the whole animation at a fixed fps.
            for i in range(1, steps):
                u = i / steps
                left, right = sin(angle * (1 - u)) / sin(angle), sin(angle * u) / sin(angle)
                row = tuple(a * left + b * right for a, b in zip(previous, value, strict=True))
                yield last + (t - last) * u, local(row)
        yield t, local(value)
        previous, last = value, t


def _curve(action, arm, bone, path, pairs, start, fps):
    pb = arm.pose.bones[bone]
    prop = pb.path_from_id("location" if path == "translation" else "rotation_quaternion")
    frames, keys = [], []
    for t, value in pairs:
        frame, = unpack("<f", pack("<f", start + fps * t))
        if not isfinite(frame) or (frames and frame <= frames[-1]):
            raise ValueError("Animation keys are too close together for this Blender timeline")
        frames.append(frame)
        keys.append(value)
    for axis, column in enumerate(zip(*keys, strict=True)):
        if hasattr(action, "fcurve_ensure_for_datablock"):
            fc = action.fcurve_ensure_for_datablock(arm, prop, index=axis, group_name=bone)
        else:  # Blender 4.2 through 4.4
            fc = action.fcurves.new(prop, index=axis, action_group=bone)
        points = fc.keyframe_points
        points.add(len(frames))
        points.foreach_set("co", [v for point in zip(frames, column, strict=True) for v in point])
        for point in points:
            point.interpolation = "LINEAR"
        fc.update()


def _tracks(clip, glb, nodes, joints, expected):
    result = {}
    clock = None
    for channel in clip["channels"]:
        target, index = channel["target"], channel["sampler"]
        j, path = target["node"], target["path"]
        if (type(j) is not int or j not in joints or path not in ("rotation", "translation")
                or type(index) is not int or not 0 <= index < len(clip["samplers"])):
            raise ValueError("Invalid animation channel on this skeleton")
        key = nodes[j]["name"], path
        sampler = clip["samplers"][index]
        if key in result or sampler.get("interpolation", "LINEAR") != "LINEAR":
            raise ValueError("Expected one LINEAR animation channel per bone property")
        for field, kind in (("input", "SCALAR"), ("output", "VEC4" if path == "rotation" else "VEC3")):
            i = sampler[field]
            accessors = glb.json["accessors"]
            if (type(i) is not int or not 0 <= i < len(accessors) or accessors[i]["type"] != kind
                    or accessors[i]["componentType"] != 5126):
                raise ValueError("Invalid animation accessor")
        times, values = glb.accessor(sampler["input"]), glb.accessor(sampler["output"])
        if (len(times) < 2 or len(times) != len(values) or times[0] != 0 or any(not isfinite(t) for t in times)
                or any(b <= a for a, b in zip(times, times[1:])) or (clock is not None and times != clock)
                or any(not isfinite(v) for row in values for v in row)):
            raise ValueError("Animation needs increasing times and matching finite keys")
        clock = times
        result[key] = j, times, values
    if not result:
        raise ValueError("Animation contains no bone tracks")
    if expected:
        named = {(b, path) for path in ("rotation", "translation") for b in expected[path + "s"]}
        if (set(result) != named or len(clock) != expected["keys"]
                or abs(clock[-1] - expected["duration_s"]) > max(1e-6, clock[-1] * 1e-6)):
            raise ValueError("Animation tracks do not match this asset's sidecar")
    return result


def install(coll, arm, obj_name, glb, nodes, joints, turn, skeleton):
    """The standalone diagnostic remains active. Scene placements start at rest."""
    takes = {c["name"]: c for c in skeleton.get("clips", [])}
    diagnostic = None
    if "greenware_scene_asset" not in coll:
        diagnostic = skeleton["clip"]["name"]
        takes[diagnostic] = None
    clips = glb.json.get("animations", [])
    if len(takes) != len(clips) or {c["name"] for c in clips} != set(takes):
        raise ValueError("Missing or unexpected animation on this skeleton. Rebuild the bundle.")
    if not clips:
        return
    tracks = {c["name"]: _tracks(c, glb, nodes, joints, takes[c["name"]]) for c in clips}
    properties = sorted({key for take in tracks.values() for key in take})
    digest = hashlib.sha256()
    scene = bpy.context.scene
    start, fps = scene.frame_start, scene.render.fps / scene.render.fps_base
    data = arm.animation_data_create()
    refs = {}
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    for name, take in tracks.items():
        action = bpy.data.actions.new(f"{obj_name}_{name}")
        data.action = action
        action["greenware_name"] = name
        refs[str(len(refs))] = action
        for bone, path in properties:
            if (bone, path) in take:
                j, times, values = take[bone, path]
                digest.update(json.dumps([name, bone, path, times, values], allow_nan=False,
                                         separators=(",", ":")).encode())
                pairs = _samples(nodes[j], path, times, values, turn)
            else:
                # Even switching from the Action Editor must not leave the previous take's
                # unkeyed turns or translations behind.
                pairs = [(0., (0., 0., 0.) if path == "translation" else (1., 0., 0., 0.))]
            _curve(action, arm, bone, path, pairs, start, fps)
    # Native ID links keep unselected Actions alive on save without fake users or name lookups.
    arm["greenware_actions"] = refs
    coll["greenware_motion_hash"] = digest.hexdigest()
    data.action = None
    if diagnostic:
        initial = play(arm, diagnostic)
        arm["greenware_clip"] = {"name": diagnostic, "action": initial.name, "frame_start": start, "fps": fps}
