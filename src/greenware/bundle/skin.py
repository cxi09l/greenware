"""The skeleton in the bundle (M0-20): each bone's node, the inverse bind matrices, the test clip, and the
sidecar's `skeleton` table.

In the GLB, node 0 is the asset's root, holding the skinned mesh and the skin; the bones are its children, in
the order declared (a parent before its children). Each bone's node is its frame in glTF's frame, relative to its
parent bone; through the frame change a bone runs along its node's own +Y, as glTF's bones usually do. A bone
node's place and turn are stored as 32-bit numbers, so the test clip's rest keys equal them exactly and its first
moment is the bind pose; the inverse bind matrices are worked out from those same stored numbers.

The test clip, `test`, turns one bone at a time about its own X: for bone i, rest at 4i seconds, the top of its
range at 4i+1, rest at 4i+2, the bottom at 4i+3; after the last bone, rest, then every bone at once 20 degrees
about a slanted axis in its own frame, then rest. Keys fall on whole seconds, LINEAR. The samples the engines are
checked at are the ends of each range and the combined pose: never a clip's last key, where a looping player
wraps back to the start (measured in three.js and Unity).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from greenware.author.bones import BLEND, COMBINED_AXIS, COMBINED_DEG, INFLUENCES, WEIGHT_RULE, clip_range
from greenware.bundle.clips import Clip
from greenware.bundle.frame import TO_GLTF
from greenware.bundle.glb import GlbNode, quaternion
from greenware.draw.bones import bone_frames

CLIP = "test"


@dataclass
class GlbSkin:
    bones: list[GlbNode]  # glTF's frame, each relative to its parent bone (the root to the asset's root node)
    ibm: np.ndarray  # (n, 4, 4) float32: each bone's rest place in the asset, inverted
    times: np.ndarray  # (k,) float32: the clip's keys, in seconds
    rotations: np.ndarray  # (n, k, 4) float32: each bone's local turn at each key, (x, y, z, w)
    clip: str = CLIP
    clips: list[Clip] = field(default_factory=list)


def _f32(values) -> list[float]:
    """As the GLB stores them; a value within 1e-12 of 0 (an arithmetic remainder) is 0."""
    return [float(np.float32(v)) + 0.0 if abs(float(v)) > 1e-12 else 0.0 for v in values]


def matrix(translation, rotation) -> np.ndarray:
    """A node's 4x4 from its place and its unit quaternion (x, y, z, w)."""
    x, y, z, w = (float(c) for c in rotation)
    n = math.sqrt(x * x + y * y + z * z + w * w)
    x, y, z, w = x / n, y / n, z / n, w / n
    m = np.eye(4)
    m[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                 [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                 [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    m[:3, 3] = [float(t) for t in translation]
    return m


def worlds(bones: list[GlbNode], rotations=None, translations=None) -> list[np.ndarray]:
    """Each bone's place in the asset, in glTF's frame: at rest, or with these local turns."""
    index = {b.name: i for i, b in enumerate(bones)}
    out: list[np.ndarray] = []
    for i, b in enumerate(bones):
        local = matrix(b.translation if translations is None else translations[i],
                       b.rotation if rotations is None else rotations[i])
        out.append(out[index[b.parent]] @ local if b.parent else local)
    return out


def qmul(a, b) -> np.ndarray:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz])


def about(axis, degrees: float) -> np.ndarray:
    a = np.asarray(axis, dtype=np.float64)
    a = a / math.sqrt(float(a[0] * a[0] + a[1] * a[1] + a[2] * a[2]))
    h = math.radians(degrees) / 2.0
    return np.array([a[0] * math.sin(h), a[1] * math.sin(h), a[2] * math.sin(h), math.cos(h)])


def bone_nodes(record) -> list[GlbNode]:
    """Each bone's node in glTF's frame, relative to its parent bone, stored as 32-bit numbers."""
    frames = bone_frames(record)
    c = np.eye(4)
    c[:3, :3] = TO_GLTF
    out = []
    for b in record.bones:
        local = np.linalg.inv(frames[b.on]) @ frames[b.name] if b.on else frames[b.name]
        g = c @ local @ c.T
        out.append(GlbNode(b.name, b.on, _f32(g[:3, 3]), _f32(quaternion(g[:3, :3]))))
    return out


def clip_keys(n: int) -> tuple[list[float], list[float]]:
    """The test clip's key times and the times the engines are checked at, for n bones."""
    keys = [float(t) for t in range(4 * n + 3)]
    samples = sorted([float(4 * i + 1) for i in range(n)] + [float(4 * i + 3) for i in range(n)] + [4.0 * n + 1])
    return keys, samples


def make_skin(record) -> GlbSkin:
    nodes = bone_nodes(record)
    n = len(nodes)
    keys, _ = clip_keys(n)
    combined = TO_GLTF @ np.asarray(COMBINED_AXIS, dtype=np.float64)  # the bone's own frame, as its node holds it
    rotations = np.zeros((n, len(keys), 4), dtype=np.float64)
    for i, (b, node) in enumerate(zip(record.bones, nodes)):
        rest = np.asarray(node.rotation, dtype=np.float64)
        low, high = clip_range(b.role)
        turns = {4 * i + 1: about((1, 0, 0), high), 4 * i + 3: about((1, 0, 0), low),
                 4 * n + 1: about(combined, COMBINED_DEG)}
        for k in range(len(keys)):
            q = rest if k not in turns else qmul(rest, turns[k])
            if k and float(q @ rotations[i, k - 1]) < 0:  # each key on the same side as the one before
                q = -q
            rotations[i, k] = q
    ibm = np.asarray([np.linalg.inv(w) for w in worlds(nodes)], dtype=np.float32)
    return GlbSkin(nodes, ibm, np.asarray(keys, dtype=np.float32), rotations.astype(np.float32))


def skeleton_table(record, notes: dict | None = None) -> dict:
    """The sidecar's `skeleton`: the bones (each one's parent, role, length, and head and axes in the asset at
    rest, in the program's frame), the weight rule, and the test clip. With skin() requests, `notes` (from
    draw/skin.skin) says how each named group was weighted, and how the smooth solve went (M2-01)."""
    frames = bone_frames(record)
    bones = []
    for b in record.bones:
        f = frames[b.name]
        entry = {"name": b.name, "parent": b.on or record.asset, "length": float(b.length),
                 "head": [round(float(x), 6) + 0.0 for x in f[:3, 3]],
                 "axes": [[round(float(x), 6) + 0.0 for x in f[:3, k]] for k in range(3)]}
        if b.role is not None:
            entry["role"] = b.role
        bones.append(entry)
    keys, samples = clip_keys(len(bones))
    weights: dict = {"rule": WEIGHT_RULE, "blend": BLEND}
    if record.levels is not None:
        weights["far"] = "nearest-full-surface-per-part"
    if notes and notes.get("authored_parts") and record.levels is not None:
        weights["authored_far"] = "retained-vertex"
    if notes:
        weights.update(notes)  # groups: {group: {"rule": "smooth"} or {"rule": "rigid", "bone": ...}}; smooth: ...
    return {
        "bones": bones,
        "influences": INFLUENCES,
        "weights": weights,
        "clip": {"name": CLIP, "interpolation": "LINEAR", "duration_s": keys[-1], "keys_s": keys,
                 "samples_s": samples, "ranges": {b.name: list(clip_range(b.role)) for b in record.bones},
                 "combined": {"axis": list(COMBINED_AXIS), "deg": COMBINED_DEG}},
    }
