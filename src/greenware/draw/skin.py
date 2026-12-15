"""Skin weights (M0-20), by the rule "joint-planes-1" (a proposal).

Each bone but the root meets its parent at a joint, at its head. A joint is a plane: its normal is the mean of
the two bones' directions where one carries on from the other's tail (a chain, such as a knee), and the child's
own direction otherwise (a branch, such as a hip leaving the pelvis). Across a band a quarter of the shorter
bone's length either side of the plane, a vertex's share passes smoothly from the parent to the child, half and
half on the plane itself, so a knee stays closed in every pose. A branch only reaches as far round the child's
axis as the child's own limb is thick there (the lateral gate), so the left thigh does not pull the right of the
pelvis. A vertex is weighted by where it is relative to the joints, never by the order of its rings
(the lessons: weight by place along the surface).

A vertex of a part on bone B gives its parent the parent's share at B's own joint, each of B's children the
child's share at that child's joint, and keeps the rest for B. At most four bones a vertex: the four largest,
ties by bone order. The automatic rules store whole 255ths, summing to exactly 255. Explicit mesh weights can
also use whole 65535ths. A target that stores only eight bits per weight can round those values again.

Everything is computed from the positions as the GLB stores them (32-bit), with the arithmetic written out
element by element, so the same weights come out on every machine.
"""
from __future__ import annotations

import numpy as np

from greenware.author.bones import BLEND
from greenware.draw.bones import bone_frames, tail
from greenware.record.weights import quantised as _quantised


def _smooth(t: np.ndarray) -> np.ndarray:
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _dot(p: np.ndarray, v: np.ndarray) -> np.ndarray:
    return p[:, 0] * v[0] + p[:, 1] * v[1] + p[:, 2] * v[2]


class Joint:
    """Where a bone meets its parent: the plane, its band and how far round the child's axis it reaches."""

    def __init__(self, child: int, parent: int, centre, normal, axis, width: float, chain: bool = False) -> None:
        self.child, self.parent, self.chain = child, parent, chain
        self.centre = np.asarray(centre, dtype=np.float64)
        self.normal = np.asarray(normal, dtype=np.float64)
        self.axis = np.asarray(axis, dtype=np.float64)
        self.width = float(width)
        self.reach = 0.0  # the child's limb's thickness about its axis near the plane

    def offset(self, pos: np.ndarray) -> np.ndarray:
        return _dot(pos - self.centre, self.normal)

    def radius(self, pos: np.ndarray) -> np.ndarray:
        rel = pos - self.centre
        along = _dot(rel, self.axis)
        side = rel - along[:, None] * self.axis
        return np.sqrt(side[:, 0] * side[:, 0] + side[:, 1] * side[:, 1] + side[:, 2] * side[:, 2])

    def share(self, pos: np.ndarray) -> np.ndarray:
        """The child's share: 0 well on the parent's side, 1/2 on the plane, 1 well on the child's side."""
        d = self.offset(pos)
        if self.width <= 0.0:
            return (d >= 0.0).astype(np.float64)
        return _smooth((d + self.width) / (2.0 * self.width))

    def gate(self, pos: np.ndarray) -> np.ndarray:
        """1 within the child's limb, falling to 0 a band's width beyond it."""
        rho = self.radius(pos)
        if self.width <= 0.0:
            return (rho <= self.reach).astype(np.float64)
        return 1.0 - _smooth((rho - self.reach) / self.width)


def joints(record) -> list[Joint]:
    """Each non-root bone's joint with its parent, in bone order."""
    frames = bone_frames(record)
    bones = record.bones or []
    index = {b.name: i for i, b in enumerate(bones)}
    out = []
    for i, b in enumerate(bones):
        if b.on is None:
            continue
        parent = bones[index[b.on]]
        fc, fp = frames[b.name], frames[parent.name]
        zc, zp = fc[:3, 2], fp[:3, 2]
        centre = fc[:3, 3]
        chained = (parent.length > 0 and float(np.abs(centre - tail(fp, parent.length)).max()) < 1e-9
                   and float(zp[0] * zc[0] + zp[1] * zc[1] + zp[2] * zc[2]) > -0.999)
        if chained:
            m = zp + zc
            normal = m / np.sqrt(m[0] * m[0] + m[1] * m[1] + m[2] * m[2])
        else:
            normal = zc
        lengths = [float(x) for x in (parent.length, b.length) if x > 0]
        out.append(Joint(i, index[parent.name], centre, normal, zc, BLEND * min(lengths) if lengths else 0.0, chained))
    return out


def _reach(js: list[Joint], own: list[str], index: dict[str, int], stored: dict[int, np.ndarray]) -> None:
    """How thick each child's own limb is near its joint: `stored` holds each part's points."""
    for j in js:
        for part, pos in stored.items():
            if index[own[part]] != j.child:
                continue
            near = np.abs(j.offset(pos)) <= j.width
            if near.any():
                j.reach = max(j.reach, float(j.radius(pos[near]).max()))


def over_joints(record, meshes: dict[int, tuple]) -> list[str]:
    """A warning for each skinned sweep whose triangles turn over in the test clip (M2-05, a proposal). `meshes` holds
    each part's positions and normals in the asset at rest, as the GLB stores them, its triangles, and its stored
    joints and weights.

    A sweep is posed only where its path runs on past a joint, at the times the test clip turns that joint's bone:
    one bone at a time, never several together. Past one joint, it is posed only where the next bone's own parts are
    thinner than the sweep there: a joint whose next bone has a part as thick, and a sweep that ends at a joint, are
    not posed, though at the clip's far end such joints can turn tens of triangles over (posing them would warn on the
    figure programs' knees, with no step that mends it). The warning says what was measured: how many triangles turn
    over, each counted once, under the first bone whose turn does it, and where their middle is; and the step for the sweep's shape: past
    one joint, a part on the next bone as thick as the sweep; past more, a sweep for each bone."""
    from greenware.bundle.skin import clip_keys
    from greenware.draw.curved import _sweep_input
    from greenware.draw.merge import world_transforms
    from greenware.draw.mesh import place

    bones = record.bones or []
    index = {b.name: i for i, b in enumerate(bones)}
    up = {i: index[b.on] for i, b in enumerate(bones) if b.on is not None}
    own = record.bone_of_parts()
    js = joints(record)
    _reach(js, own, index, {part: m[0] for part, m in meshes.items()})
    times = clip_keys(len(bones))[1]
    worlds = world_transforms(record, 0)

    def under(bone: int, top: int) -> bool:  # bone is top, or further down from it
        while bone != top and bone in up:
            bone = up[bone]
        return bone == top

    out = []
    rules = record.skin_rules() if record.skin else {}
    for part, m in meshes.items():
        pos, nrm, tri = m[:3]
        p = record.parts[part]
        rule = rules.get(p.group, ("joint-planes",))[0]
        if p.shape.kind != "sweep" or rule == "rigid":
            continue  # a rigid group's vertices all follow one bone: nothing in it can turn over
        if rule in ("smooth", "transfer"):  # pose the weights actually stored in the mesh
            out += _over_stored(record, part, p, m, len(bones), rule)
            continue
        bone, reach = index[own[part]], _sweep_input(p.shape.params)[5]
        into = np.asarray(worlds[part], np.float64) @ np.asarray(place(p.shape.at, p.shape.turn), np.float64)
        path = np.asarray(p.shape.params["path"], np.float64) @ into[:3, :3].T + into[:3, 3]  # in the asset
        past = [j for j in js if j.chain and under(j.parent, bone) and _beyond(path, j.centre) > reach]
        if not past or (len(past) == 1 and past[0].parent == bone
                        and float(past[0].gate(pos[past[0].offset(pos) > 0.0]).min(initial=1.0)) >= 0.9):
            continue  # past no joint; or past one whose next bone has a part as thick as the sweep there
        rest = posed_flips(record, js, bone, pos, nrm, tri, [0.0])  # over at rest already: not the clip's doing
        seen, counted = rest, []
        for j in past:
            when = [t for t in times if t in (4 * j.child + 1.0, 4 * j.child + 3.0)]
            over = posed_flips(record, js, bone, pos, nrm, tri, when) & ~seen
            seen = seen | over
            if over.any():
                counted.append((bones[j.child].name, int(over.sum())))
        if not counted:
            continue
        x, y, z = np.round(pos[tri[seen & ~rest]].mean(axis=(0, 1)), 3) + 0.0
        said = (f"skin: part {part} ({p.group}) turns {sum(n for _, n in counted)} triangles over near "
                f"({x:g}, {y:g}, {z:g}) as ")
        if len(past) == 1:
            child = bones[past[0].child].name
            out.append(said + f"bone {child} turns in the test clip: the sweep runs on past the joint where {child} "
                       f"starts; give {child} a part as thick as the sweep there")
        else:
            turning = (f"bone {counted[0][0]} turns" if len(counted) == 1 else
                       "bones " + ", ".join(f"{name} ({n})" for name, n in counted) + " turn")
            names = ", ".join(bones[j.child].name for j in past)
            out.append(said + f"{turning} in the test clip: the sweep runs on past the joints where "
                       f"{names} start, and a sweep bends well at one joint; end it at each of those joints and start "
                       "another sweep on the next bone")
    return out


def _over_stored(record, part: int, p, m: tuple, bones: int, rule: str = "smooth") -> list[str]:
    """The turn-over warning for a sweep in a smooth group (M2-01), posed with its stored weights at the top and the
    bottom of each bone's range in the test clip, one bone at a time; or a warning that it could not be checked."""
    from greenware.bundle.frame import to_gltf
    from greenware.bundle.pose import skinning
    from greenware.bundle.skin import make_skin

    if len(m) < 5 or m[3] is None:
        return [f"skin: part {part} ({p.group}) has {rule} weights that could not be read back, so whether its "
                "triangles turn over in the test clip was not checked"]
    pos, nrm, tri, ids, w = m
    rig = make_skin(record)
    gp, gn = to_gltf(np.asarray(pos, np.float64)), to_gltf(np.asarray(nrm, np.float64))
    tri = np.asarray(tri, np.int64)
    ids = np.asarray(ids, np.int64)

    def over(t: float) -> np.ndarray:
        take = np.einsum("vk,vkij->vij", np.asarray(w, np.float64), skinning(rig, t)[ids])
        at = np.einsum("vij,vj->vi", take[:, :3, :3], gp) + take[:, :3, 3]
        lean = np.einsum("vij,vj->vi", take[:, :3, :3], gn)
        face = np.cross(at[tri[:, 1]] - at[tri[:, 0]], at[tri[:, 2]] - at[tri[:, 0]])
        return np.einsum("ij,ij->i", face, lean[tri].sum(axis=1)) <= 0

    seen = over(0.0)
    rest, counted = seen.copy(), []
    names = [b.name for b in record.bones or []]
    for b in range(bones):
        now = (over(4.0 * b + 1.0) | over(4.0 * b + 3.0)) & ~seen
        seen |= now
        if now.any():
            counted.append((names[b], int(now.sum())))
    if not counted:
        return []
    x, y, z = np.round(pos[tri[seen & ~rest]].mean(axis=(0, 1)), 3) + 0.0
    turning = (f"bone {counted[0][0]} turns" if len(counted) == 1 else
               "bones " + ", ".join(f"{name} ({n})" for name, n in counted) + " turn")
    return [f"skin: part {part} ({p.group}) turns {sum(n for _, n in counted)} triangles over near ({x:g}, {y:g}, "
            f"{z:g}) as {turning} in the test clip, with its {rule} weights: the sweep bends at more joints than its "
            "rings can follow; end it at those joints and start another sweep on the next bone, or give it more "
            "rings where it bends"]


def _beyond(path: np.ndarray, point: np.ndarray) -> float:
    """How far a path runs on after the place on it nearest `point`."""
    step = np.diff(path, axis=0)
    size = np.linalg.norm(step, axis=1)
    t = np.clip(np.einsum("ij,ij->i", point - path[:-1], step) / np.maximum(size * size, 1e-30), 0.0, 1.0)
    i = int(np.argmin(np.linalg.norm(path[:-1] + t[:, None] * step - point, axis=1)))
    return float((1.0 - t[i]) * size[i] + size[i + 1:].sum())


def posed_flips(record, js: list[Joint], bone: int, positions, normals, triangles, times) -> np.ndarray:
    """Which triangles of a part on `bone`, weighted by the joints `js`, turn over against their corners' normals at
    any of `times` in the test clip. Positions and normals are in the asset at rest."""
    from greenware.bundle.frame import to_gltf
    from greenware.bundle.pose import skinning
    from greenware.bundle.skin import make_skin

    ids, weights = _weights(js, bone, positions)
    rig = make_skin(record)
    tri = np.asarray(triangles, dtype=np.int64)
    pos, nrm = to_gltf(np.asarray(positions, np.float64)), to_gltf(np.asarray(normals, np.float64))
    over = np.zeros(len(tri), dtype=bool)
    for t in times:
        take = np.einsum("vk,vkij->vij", weights.astype(np.float64), skinning(rig, t)[ids.astype(np.int64)])
        at = np.einsum("vij,vj->vi", take[:, :3, :3], pos) + take[:, :3, 3]
        lean = np.einsum("vij,vj->vi", take[:, :3, :3], nrm)
        face = np.cross(at[tri[:, 1]] - at[tri[:, 0]], at[tri[:, 2]] - at[tri[:, 0]])
        over |= np.einsum("ij,ij->i", face, lean[tri].sum(axis=1)) <= 0
    return over


def _weights(js: list[Joint], b: int, pos: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The bones and weights of the points `pos` of a part on bone `b`."""
    involved, others = [b], []
    for j in js:
        if j.child == b:
            involved.append(j.parent)
            others.append((1.0 - j.share(pos)) * j.gate(pos))
    for j in js:
        if j.parent == b:
            involved.append(j.child)
            others.append(j.share(pos) * j.gate(pos))
    w = np.zeros((len(pos), len(involved)))
    for k, col in enumerate(others, start=1):
        w[:, k] = col
    w[:, 0] = np.maximum(0.0, 1.0 - w[:, 1:].sum(axis=1)) if others else 1.0
    return _quantised(w, np.asarray(involved, dtype=np.int64))


def skin(record, drawn: list) -> dict | None:
    """Set each drawn part's mesh.joints and mesh.weights: `drawn` is [(part record, mesh in the asset)]. Groups
    named in skin() are weighted as asked (M2-01): rigid on one bone, or smooth (draw/smooth.py); the rest by the
    joint planes. Returns how the skin() requests were met, for the sidecar, or None when there are none."""
    notes = _layers(record, drawn)
    supplied = {p.id: p.shape.params.get("weight_bits", 8) for p, _ in drawn if "weights" in p.shape.params}
    if supplied:
        notes = notes or {}
        notes["authored_parts"] = list(supplied)
        if 16 in supplied.values():
            notes["authored_weight_bits"] = {str(key): bits for key, bits in supplied.items()}
    return notes


def _layers(record, drawn):
    slot_of = record.slot_of_groups()
    transfers = {group: r.over for r in record.skin or [] if r.rule == "transfer" for group in r.groups}
    if not slot_of and not transfers:
        return _weight_layer(record, drawn)
    # Slots share the skeleton. The body defines joint reach for its own vertices, and each
    # garment may extend that reach for itself alone. A smooth solve welds coincident points,
    # so even two garments with identical seams must be solved on separate surfaces.
    layers: dict[str | tuple[str, str] | None, list] = {None: []}
    for p, mesh in drawn:
        key = ("garment", p.group) if p.group in transfers else slot_of.get(p.group)
        layers.setdefault(key, []).append((p, mesh))
    reach = joints(record)
    notes = _weight_layer(record, layers.pop(None), reach)
    for parts in layers.values():
        from copy import copy

        layer = _weight_layer(record, parts, [copy(joint) for joint in reach])
        if layer is None or "smooth" not in layer:
            continue
        if "smooth" not in notes:
            notes["smooth"] = layer["smooth"]
            continue
        # Each group belongs to exactly one layer. Sum solver counts once per surface.
        for key in ("pieces", "joint_planes_pieces", "held"):
            notes["smooth"][key] += layer["smooth"][key]
        for key in ("far", "joint_planes_parts"):
            if key in layer["smooth"]:
                notes["smooth"].setdefault(key, {}).update(layer["smooth"][key])
    if transfers:
        from greenware.draw.transfer import transfer

        for group, sources in transfers.items():
            garment = [m for p, m in drawn if p.group == group]
            if not garment:
                continue
            body = [m for p, m in drawn if p.group in sources]
            notes["groups"][group] = {"rule": "transfer", "over": sources, **transfer(body, garment)}
    return notes


def _weight_layer(record, drawn: list, js: list[Joint] | None = None) -> dict | None:
    """Weight one surface, adding its own reach to the joint planes passed in."""
    bones = record.bones or []
    index = {b.name: i for i, b in enumerate(bones)}
    own = record.bone_of_parts()
    if js is None:
        js = joints(record)
    stored = {p.id: np.asarray(m.positions, dtype=np.float32).astype(np.float64) for p, m in drawn}
    _reach(js, own, index, stored)
    for p, mesh in drawn:
        if mesh.joints is None:
            mesh.joints, mesh.weights = _weights(js, index[own[p.id]], stored[p.id])
    if not record.skin:
        return None
    rules = record.skin_rules()
    every = np.arange(len(bones), dtype=np.int64)
    for p, mesh in drawn:
        rule, bone = rules[p.group]
        if rule == "rigid":
            w = np.zeros((len(stored[p.id]), len(bones)))
            w[:, index[bone]] = 1.0
            mesh.joints, mesh.weights = _quantised(w, every)
    smooth = [(p, mesh) for p, mesh in drawn if rules[p.group][0] == "smooth"]
    groups: dict[str, dict] = {}
    for g, (rule, bone) in rules.items():
        if rule == "rigid":
            groups[g] = {"rule": "rigid", "bone": bone}
        elif rule == "smooth":
            groups[g] = {"rule": "smooth"}
    notes = {"groups": groups}
    if smooth:
        from greenware.draw.smooth import MAX_ITER, SOLVER, STEP, solve

        sizes = [len(stored[p.id]) for p, _ in smooth]
        start = np.cumsum([0] + sizes)
        pos = np.concatenate([stored[p.id] for p, _ in smooth])
        tri = np.concatenate([np.asarray(m.indices, np.int64).reshape(-1, 3) + start[k]
                              for k, (_, m) in enumerate(smooth)])
        w, keep, counts = solve(record, pos, tri)
        from greenware.draw.smooth import REACH

        far, share = counts.pop("far"), counts.pop("far_share")
        for k, (p, mesh) in enumerate(smooth):
            part_w, part_keep = w[start[k]:start[k + 1]], keep[start[k]:start[k + 1]]
            part_w = part_w.copy()
            part_w[part_keep] = 0.0
            part_w[part_keep, 0] = 1.0  # a stand-in, replaced below
            ids, weights = _quantised(part_w, every)
            if part_keep.any():  # a piece that held no bone keeps the joint-planes rule
                ids[part_keep], weights[part_keep] = mesh.joints[part_keep], mesh.weights[part_keep]
            mesh.joints, mesh.weights = ids, weights
        notes["smooth"] = {"solver": SOLVER, "max_iter": MAX_ITER, "step": STEP, **counts}
        leaning: dict[str, dict] = {}
        for k, (p, _) in enumerate(smooth):
            f = far[start[k]:start[k + 1]]
            if f.any():
                g = leaning.setdefault(p.group, {"vertices": 0, "share": 0.0, "reach": REACH})
                g["vertices"] += int(f.sum())
                g["share"] = max(g["share"], round(float(share[start[k]:start[k + 1]][f].max()), 4))
        if leaning:
            notes["smooth"]["far"] = leaning
        kept: dict[str, list[int]] = {}
        for k, (p, _) in enumerate(smooth):
            if keep[start[k]:start[k + 1]].any():
                kept.setdefault(p.group, []).append(p.id)
        if kept:
            notes["smooth"]["joint_planes_parts"] = kept
    return notes


def skin_warnings(sidecar: dict) -> list[str]:
    """A warning for each group asked to be smooth whose parts, or some of them, kept the joint-planes rule because
    their piece of surface held no bone (M2-01)."""
    weights = (sidecar.get("skeleton") or {}).get("weights") or {}
    smooth = weights.get("smooth") or {}
    out = []
    for group, row in (weights.get("groups") or {}).items():
        if row.get("unmatched"):
            out.append(f"skin: {row['unmatched']} vertices of {group} kept their joint-plane weights. No nearby "
                       f"matching surface of {', '.join(row['over'])} touched that piece. Name the body group "
                       "under it with over=, or weight the piece separately")
    for group, parts in (smooth.get("joint_planes_parts") or {}).items():
        which = f"part {parts[0]}" if len(parts) == 1 else "parts " + ", ".join(map(str, parts))
        out.append(f"skin: group {group} asked for smooth weights, but {which} kept the joint-planes rule: no vertex "
                   "there lies along the middle of a bone, outside the joints' blend bands, so the solve held "
                   "nothing; give the part rings along its bones (a mesh, or a sweep), or name its group rigid on a "
                   "bone")
    for group, f in (smooth.get("far") or {}).items():
        out.append(f"skin: group {group} has {f['vertices']} vertices that lean on bones more than {f['reach']} "
                   f"steps from their leading bone in the skeleton (up to {f['share']:.0%} of a vertex's weight), so "
                   "a turn there pulls on far-off skin; give those bones their own parts, or split the surface where "
                   "the limbs part")
    return out
