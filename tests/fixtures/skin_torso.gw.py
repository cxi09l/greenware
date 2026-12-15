"""M2-01's torso: one connected surface from the chest to the ankles, over a hip, spine and two legs, weighted smoothly.

The surface is the boundary of capsules round the bones, joined smoothly where they meet, found by marching cubes on
the left half of a grid (x from 0) and mirrored, so the right half is exactly the left's mirror and the vertices on
the centre plane are shared. It is the hard case for smooth weights: the hip, where the spine and both thighs meet on
one skin. It needs libigl, as smooth weights do."""
import numpy as np

from greenware import Asset, geom, mesh

PARAMS = {"step": 0.016}

SKELETON = [
    {"name": "hips", "on": None, "at": (0, 0, 1.0), "length": 0.10, "role": "hips"},
    {"name": "spine", "on": "hips", "length": 0.40, "role": "spine"},
    {"name": "thigh_L", "on": "hips", "at": (0.09, 0, 0), "toward": (0.05, 0, -1), "length": 0.44,
     "role": "left_upper_leg"},
    {"name": "shin_L", "on": "thigh_L", "length": 0.42, "role": "left_lower_leg"},
]
RADIUS = {"hips": 0.14, "spine": 0.13, "thigh": 0.07, "shin": 0.05}
JOIN = 0.04  # how far the capsules blend into one another where they meet, in metres


def _capsule(p, head, tail, radius):
    d = tail - head
    length = float(np.sqrt(d @ d))
    u = d / length
    along = np.clip((p - head) @ u, 0.0, length)
    return np.linalg.norm(p - head - along[:, None] * u, axis=1) - radius


def surface(frames, lengths, step):
    """The left half by marching cubes, then mirrored; in the asset's frame."""
    import igl

    lo, hi = np.array([0.0, -0.24, 0.10]), np.array([0.30, 0.24, 1.60])
    n = np.round((hi - lo) / step).astype(int) + 1
    xs, ys, zs = (np.linspace(lo[k], hi[k], n[k]) for k in range(3))
    z, y, x = np.meshgrid(zs, ys, xs, indexing="ij")
    grid = np.stack([x.ravel(), y.ravel(), z.ravel()], 1)
    field = None
    for name, f in frames.items():
        head = f[:3, 3]
        tail = head + f[:3, 2] * lengths[name]
        r = RADIUS[name.split("_")[0]]
        for sign in ((1.0,) if not name.endswith("_L") else (1.0, -1.0)):  # each leg and its mirror
            m = np.array([sign, 1.0, 1.0])
            d = _capsule(grid, head * m, tail * m, r)
            if field is None:
                field = d
            else:  # a smooth minimum, so the capsules join without a crease
                h = np.clip(0.5 + 0.5 * (d - field) / JOIN, 0.0, 1.0)
                field = d * (1.0 - h) + field * h - JOIN * h * (1.0 - h)
    # Keep the surface a tenth of a step from every grid point, so marching cubes makes no sliver edges.
    field = np.where(np.abs(field) < 0.1 * step, np.where(field < 0.0, -0.1, 0.1) * step, field)
    v, f, _ = igl.marching_cubes(field, grid, int(n[0]), int(n[1]), int(n[2]))
    v = np.asarray(v, np.float64)
    v[np.abs(v[:, 0]) < 1e-12, 0] = 0.0
    mv, mf = geom.mirror_mesh(v, f, axis="x")
    mv[:, 0] = np.where(mv[:, 0] == 0.0, 0.0, mv[:, 0])  # no -0.0 on the plane
    both = np.concatenate([v, mv])
    tri = np.concatenate([np.asarray(f, np.int64), np.asarray(mf, np.int64) + len(v)])
    welded, back = np.unique(both, axis=0, return_inverse=True)
    tri = back.reshape(-1)[tri]
    keep = (tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])
    return welded, tri[keep]


def build(p):
    from greenware.draw.bones import bone_frames
    from greenware.record.schema import PartsRecord

    a = Asset("skin_torso")
    bone = {}
    skeleton = SKELETON + geom.mirror_bones(SKELETON)
    for s in skeleton:
        bone[s["name"]] = a.bone(s["name"], on=bone.get(s["on"]), at=s.get("at"), toward=s.get("toward"),
                                 length=s.get("length", 0.0), role=s.get("role"))
    probe = Asset("skin_torso")  # the same skeleton alone, to read its frames
    pb = {}
    for s in SKELETON:
        pb[s["name"]] = probe.bone(s["name"], on=pb.get(s["on"]), at=s.get("at"), toward=s.get("toward"),
                                   length=s.get("length", 0.0), role=s.get("role"))
    from greenware import box

    probe.part(box(0.1, 0.1, 0.1), group="x", material="cloth", on=pb["hips"])
    record = PartsRecord.model_validate(probe.to_record(source="", params={}))
    frames = bone_frames(record)
    v, f = surface(frames, {s["name"]: s["length"] for s in SKELETON}, p.step)
    hips = frames["hips"]
    local = (v - hips[:3, 3]) @ hips[:3, :3]  # into the hips bone's frame
    a.part(mesh(local, f), group="body", material="cloth", on=bone["hips"])
    a.skin("body", smooth=True)
    return a
