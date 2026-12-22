"""What the two characters share when they are assembled: the choices they offer, how flat
finishes are folded into one material, and how the reduced detail levels are made.

Every surface goes through one `Surfaces` collector. It does two things before the parts
reach the asset.

Draw calls. A part whose material is a flat colour, roughness, metalness and perhaps a glow
joins one 'finish' material. Its colour moves to the vertex colours, and its roughness,
metalness and emitted light to a texel of two small palettes, so each slot draws once however
many finishes it holds. body_skin keeps its own material: runtime code finds skin by it.
Greenware has no emissive map, so the glow palette travels as the occlusion map (with no
strength) and site/scripts/pack_cast.py in the Greenware checkout moves it to the emissive slot of the runtime GLB.

Hidden surface. Skin, lining and inner layers that lie under a part which never comes off
(boots, gloves, belt, trousers, base layer; never the jacket or sleeves) are left out, with a
margin of one ring of vertices inside the covering's edge. Both sides of an overlap take the
same weights by position, so what is covered at rest stays covered in a pose.

Detail. 'source' keeps all the remaining triangles. 'web', the near level, also reduces the
rigid hardware (boots, gloves, belt), the skin and the base layer with Greenware's pose-guided
reducer; the cloth the player simulates (jacket, sleeves, trousers, straps) keeps its own
triangles. A surface goes to the reducer in pieces (by leading joint and connected shell) because
it keeps a whole piece at full detail when any one triangle of the result would turn over in a
guide pose. Piece borders are locked, so neighbours still meet.

'mid' and 'far' are distance stand-ins with a triangle budget. They join the vertices that share
a cell of a grid, a leading joint, a finish, a colour and a facing, and the cell size is chosen
to meet the budget. 'far' also folds every slot that cannot be taken off into the body's mesh.
"""
from dataclasses import dataclass, field

import numpy as np
from scipy.spatial import cKDTree
from greenware import declare, mesh
from greenware.errors import GreenwareError
from greenware.levels.guided import guided_reduce_many
from greenware.motion import rotate

from headform import linear

COSTUME = declare.choice("crimson", ["crimson", "cobalt"])
DETAIL = declare.choice("web", ["source", "web", "mid", "far"],
                        describe="source: finest body and neck. web: the near level. mid and far: reduced")

NAMED = {'body_skin'}
# What can hide each inner surface: slots that are always worn.
COVERS = {'body': ('base_layer', 'trousers', 'gloves', 'boots', 'belt'), 'lining': ('gloves',),
          'base_layer': ('trousers', 'boots', 'gloves', 'belt'), 'trousers': ('boots', 'belt')}
# The strongest light a palette texel can hold, as a multiple of white.
GLOW = 2.0
# Share of triangles asked of the reducer for each kind of surface. The face keeps its
# features at the middle distance.
TARGETS = dict(face=1., hair=1., skin=.55, garment=1., rigid=.5, base_layer=.5)
ERROR = .012
# Triangles each distance level is built to, and how much finer it keeps the head.
BUDGET = {'mid': 38000, 'far': 10000}
FINER = dict(face=.45, hair=1.2)
# The slots the player can take off; the far level keeps only these apart.
TOGGLED = ('jacket', 'sleeves')
# Loose pieces of a garment smaller than this across (metres) are left out of a level.
SMALLEST = {'web': .004, 'mid': .006, 'far': .02}
# Reducer cost limit for a level, and the most triangles handed to it as one piece.
# Slots that ride one or two bones: their parts can be reduced without harm at a bend.
RIGID = ('boots', 'gloves', 'belt')
PIECE = 600

JOINTS = ['hips', 'spine', 'chest', 'neck', 'head'] + [
    side + name for side in ('left_', 'right_')
    for name in ('shoulder', 'upper_arm', 'lower_arm', 'hand', 'upper_leg', 'lower_leg', 'foot', 'toes')]


def _parent(name):
    if name in JOINTS[:5]:
        return JOINTS[JOINTS.index(name) - 1] if name != 'hips' else None
    side, part = name.split('_', 1)
    above = dict(shoulder='chest', upper_arm='shoulder', lower_arm='upper_arm', hand='lower_arm',
                 upper_leg='hips', lower_leg='upper_leg', foot='lower_leg', toes='foot')[part]
    return above if above in ('chest', 'hips') else f'{side}_{above}'


def arm_turns(down, forward=0., elbow=0.):
    """World turns (degrees) lowering both T-pose arms, swinging them forward, then bending the elbows."""
    x, y, _ = np.eye(3)
    turns = {}
    for sign, side in ((1, 'left_'), (-1, 'right_')):
        turns[side + 'upper_arm'] = rotate(x, -forward) @ rotate(y, sign * down)
        turns[side + 'lower_arm'] = turns[side + 'hand'] = rotate(x, -forward - elbow) @ rotate(y, sign * down)
    return turns


def leg_turns(left, right):
    """World turns for each leg as (hip flexion, knee flexion) in degrees."""
    x = np.eye(3)[0]
    turns = {}
    for side, (hip, knee) in (('left_', left), ('right_', right)):
        turns[side + 'upper_leg'] = rotate(x, -hip)
        turns[side + 'lower_leg'] = turns[side + 'foot'] = turns[side + 'toes'] = rotate(x, knee - hip)
    return turns


def pose_matrices(places, turns):
    """Bind-to-posed 4x4 per joint in JOINTS order, from joint places and world turns.

    A joint without a turn follows its parent. +Z up, front -Y.
    """
    turn, at, matrices = {}, {}, []
    for name in JOINTS:
        parent = _parent(name)
        turn[name] = turns.get(name, turn[parent] if parent else np.eye(3))
        at[name] = places[name] if not parent else turn[parent] @ (places[name] - places[parent]) + at[parent]
        matrix = np.eye(4)
        matrix[:3, :3] = turn[name]
        matrix[:3, 3] = at[name] - turn[name] @ places[name]
        matrices.append(matrix)
    return np.array(matrices)


def guide_poses(marks):
    """A few working poses, as matrices in metres about the hips. The reducer protects the edges they move."""
    z = np.eye(3)[2]
    poses = [arm_turns(80, 0, 15), arm_turns(60, 20, 120), arm_turns(20, 75, 20), arm_turns(75, 0, 135),
             {**arm_turns(75, 35, 40), **leg_turns((80, 110), (80, 110))},
             {**arm_turns(75, -20, 30), **leg_turns((45, 20), (-20, 70)), 'neck': rotate(z, 15), 'head': rotate(z, 40)}]
    places = {name: (np.asarray(marks[name]) - marks['hips']) * .001 for name in JOINTS}
    return np.array([pose_matrices(places, pose) for pose in poses])


def first_hit(origins, directions, triangles, tree, spread, reach):
    """Distance along each ray to the first triangle within reach, or inf.

    tree indexes the triangle centres; spread is the farthest a triangle reaches from its centre.
    """
    best = np.full(len(origins), np.inf)
    found = tree.query_ball_point(origins + directions * reach / 2, reach / 2 + spread)
    ray = np.repeat(np.arange(len(origins)), [len(f) for f in found])
    if not len(ray):
        return best
    tri = np.concatenate([np.asarray(f, int) for f in found if f])
    a, b, c = (triangles[tri, k] for k in range(3))
    d, e1, e2 = directions[ray], b - a, c - a
    h = np.cross(d, e2)
    det = np.einsum('ij,ij->i', e1, h)
    start = origins[ray] - a
    with np.errstate(divide='ignore', invalid='ignore'):
        u = np.einsum('ij,ij->i', start, h) / det
        across = np.cross(start, e1)
        v = np.einsum('ij,ij->i', d, across) / det
        t = np.einsum('ij,ij->i', e2, across) / det
        ok = (np.abs(det) > 1e-12) & (u >= 0) & (v >= 0) & (u + v <= 1) & (t >= 0) & (t <= reach)
    np.minimum.at(best, ray[ok], t[ok])
    return best


def surface_tree(triangles):
    """What first_hit needs beside the triangles themselves."""
    centres = triangles.mean(axis=1)
    spread = float(np.linalg.norm(triangles - centres[:, None], axis=2).max())
    return cKDTree(centres), min(spread, .06)


def vertex_normals(points, faces):
    a, b, c = points[faces].transpose(1, 0, 2)
    total = np.zeros_like(points)
    np.add.at(total, faces, np.cross(b - a, c - a)[:, None])
    return total / np.maximum(np.linalg.norm(total, axis=1), 1e-12)[:, None]


def distinct(faces):
    """Drop faces that joining vertices collapsed to a line, or left as a repeat of another."""
    faces = faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 2] != faces[:, 0])]
    _, first = np.unique(np.sort(faces, axis=1), axis=0, return_index=True)
    return faces[np.sort(first)]


def _pieces(faces, count):
    """A label per vertex: which connected piece of the surface it belongs to."""
    label = np.arange(count)
    while True:
        low = label[faces].min(axis=1)
        new = label.copy()
        np.minimum.at(new, faces.ravel(), np.repeat(low, 3))
        new = new[new]
        if np.array_equal(new, label):
            return label
        label = new


def _flipped(points, normals, faces, joints, shares, poses):
    """Faces already turned against their vertex normals at rest or in a guide pose."""
    bad = np.zeros(len(faces), bool)
    for pose in [None, *poses]:
        q, n = points, normals
        if pose is not None:
            matrix = pose[joints]
            q = (np.einsum('nkab,nb->nka', matrix[:, :, :3, :3], points) + matrix[:, :, :3, 3])
            q = (q * shares[:, :, None]).sum(axis=1)
            n = (np.einsum('nkab,nb->nka', matrix[:, :, :3, :3], normals) * shares[:, :, None]).sum(axis=1)
            n = n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
        a, b, c = q.astype('f4')[faces].transpose(1, 0, 2)
        face = np.cross(b - a, c - a)
        lean = n[faces].sum(axis=1)
        limit = .02 * np.linalg.norm(face, axis=1) * np.linalg.norm(lean, axis=1)
        bad |= np.einsum('ij,ij->i', face, lean) <= limit
    return bad


def _piece_labels(faces, count, lead):
    """A piece number per face: whole shells that follow one joint, packed up to PIECE faces."""
    shell = _pieces(faces, count)[faces[:, 0]]
    keys, label, sizes = np.unique(np.c_[lead[faces[:, 0]], shell], axis=0, return_inverse=True, return_counts=True)
    packed, number, total = np.zeros(len(keys), int), 0, 0
    for i, size in enumerate(sizes):
        if total and (total + size > PIECE or keys[i, 0] != keys[i - 1, 0]):
            number, total = number + 1, 0
        packed[i], total = number, total + size
    return packed[label.ravel()]


def _reduce_each(requests):
    """Reduce every request together; if the shared call fails, one at a time, keeping failures whole."""
    try:
        return [(r.vertex_ids, r.indices) for r in guided_reduce_many(requests)]
    except GreenwareError:
        out = []
        for request in requests:
            try:
                out += [(r.vertex_ids, r.indices) for r in guided_reduce_many([request])]
            except GreenwareError:
                out.append((np.arange(len(request['positions'])), request['indices']))
        return out


@dataclass
class Part:
    group: str
    material: str
    kind: str
    points: np.ndarray
    faces: np.ndarray
    weights: dict
    normals: np.ndarray | None
    colors: np.ndarray | None
    crease_deg: float
    uv0: np.ndarray | None = field(default=None)


class Surfaces:
    def __init__(self, asset, on, marks, detail):
        self.asset, self.on, self.marks, self.detail = asset, on, marks, detail
        self.materials, self.parts, self.slots = {}, [], []

    def material(self, name, **options):
        self.materials[name] = options

    def slot(self, name):
        self.slots.append(name)

    def part(self, group, material, points, faces, *, weights, kind, normals=None, colors=None, crease_deg=54):
        """Queue one surface: points in metres about the hips, weights by bone name."""
        self.parts.append(Part(group, material, kind, np.asarray(points, float), np.asarray(faces, np.int64),
                               {k: np.asarray(v, float) for k, v in weights.items()},
                               None if normals is None else np.asarray(normals, float),
                               None if colors is None else np.asarray(colors, float), crease_deg))

    def _folds(self, name):
        # Only a flat, two-sided, opaque finish can be folded without changing how it looks.
        options = self.materials[name]
        return (name not in NAMED and options.get('double_sided') is True
                and set(options) <= {'base_color', 'roughness', 'metallic', 'double_sided',
                                     'glow', 'glow_strength'})

    def _finish_of(self, name):
        """(roughness, metalness, emitted light as a share of GLOW) of a folded material."""
        options = self.materials[name]
        light = (0., 0., 0.)
        if options.get('glow'):
            colour = options['glow']
            colour = linear(colour) if isinstance(colour, str) else np.asarray(colour, float)
            light = tuple(np.round(np.clip(colour * options.get('glow_strength', 1.) / GLOW, 0, 1), 4).tolist())
        return (options.get('roughness', 1.), options.get('metallic', 0.), light)

    def _fold(self):
        """Move each plain material's colour onto its vertices and its finish into the palette."""
        folded = [p for p in self.parts if self._folds(p.material)]
        if not folded:
            return
        finish = sorted({self._finish_of(p.material) for p in folded})
        texel = 8
        surface = np.zeros((texel, texel * len(finish), 3), np.uint8)
        light = np.zeros_like(surface)
        for i, (rough, metal, glow) in enumerate(finish):
            columns = slice(i * texel, (i + 1) * texel)
            surface[:, columns] = (255, round(rough * 255), round(metal * 255))
            glow = np.asarray(glow)
            encoded = np.where(glow <= .0031308, 12.92 * glow, 1.055 * glow ** (1 / 2.4) - .055)
            light[:, columns] = np.round(encoded * 255)
        for p in folded:
            options = self.materials[p.material]
            colour = options.get('base_color', (1, 1, 1))
            colour = linear(colour) if isinstance(colour, str) else np.asarray(colour[:3], float)
            colors = np.ones((len(p.points), 4))
            if p.colors is not None:
                colors[:, :p.colors.shape[1]] = p.colors
            colors[:, :3] *= colour
            p.colors = colors
            i = finish.index(self._finish_of(p.material))
            p.uv0 = np.tile([(i + .5) / len(finish), .5], (len(p.points), 1))
            p.material = 'finish'
        self.materials['finish'] = dict(base_color='#ffffff', roughness=1., metallic=1., mr_map=surface,
                                        occlusion_map=light, occlusion_strength=0., double_sided=True)

    def _trim(self, p):
        """Drop collapsed faces, pieces too small to see at this level, and unused vertices."""
        a, b, c = p.points[p.faces].transpose(1, 0, 2)
        keep = np.linalg.norm(np.cross(b - a, c - a), axis=1) > 1e-10
        faces = p.faces[keep]
        if p.kind == 'garment' and len(faces):
            label = _pieces(faces, len(p.points))
            low = np.full((len(p.points), 3), np.inf)
            high = -low
            np.minimum.at(low, label[faces.ravel()], p.points[faces.ravel()])
            np.maximum.at(high, label[faces.ravel()], p.points[faces.ravel()])
            size = np.linalg.norm(high - low, axis=1)
            faces = faces[size[label[faces[:, 0]]] >= SMALLEST[self.detail]]
        return faces

    def _select(self, p, rows, faces):
        p.points, p.faces = p.points[rows], faces
        p.weights = {k: v[rows] for k, v in p.weights.items()}
        for name in ('normals', 'colors', 'uv0'):
            value = getattr(p, name)
            if value is not None:
                setattr(p, name, value[rows])

    def _hide_covered(self):
        """Drop faces of inner surfaces that sit wholly under something always worn."""
        layers = {}
        for p in self.parts:
            if p.group in self.slots and p.kind == 'garment':
                layers.setdefault(p.group, []).append(p.points[p.faces])
        for p in self.parts:
            inner = ('lining' if p.group == 'gloves' and p.kind == 'skin' else 'body' if p.group == 'body'
                     else p.group if p.kind == 'garment' and p.group in COVERS else None)
            outer = [t for slot in COVERS.get(inner, ()) for t in layers.get(slot, ())]
            if not outer or not len(p.faces):
                continue
            triangles = np.concatenate(outer)
            low, high = p.points.min(axis=0) - .03, p.points.max(axis=0) + .03
            near = np.all((triangles.max(axis=1) >= low) & (triangles.min(axis=1) <= high), axis=1)
            if not near.any():
                continue
            triangles = triangles[near]
            tree, spread = surface_tree(triangles)
            normals = vertex_normals(p.points, p.faces)
            if p.normals is not None:
                normals = p.normals / np.maximum(np.linalg.norm(p.normals, axis=1), 1e-12)[:, None]
            # Covered along the normal and on four sides of it, so no glancing view sees in.
            side = np.cross(normals, [0.31, 0.53, 0.79])
            side /= np.maximum(np.linalg.norm(side, axis=1), 1e-12)[:, None]
            other = np.cross(normals, side)
            covered = np.zeros(len(p.points), bool)
            covered[p.faces] = True
            for tilt in (0 * side, side, -side, other, -other):
                rows = np.flatnonzero(covered)
                direction = normals[rows] + .7 * tilt[rows]
                direction /= np.linalg.norm(direction, axis=1)[:, None]
                hit = first_hit(p.points[rows] - direction * 1e-4, direction, triangles, tree, spread, .03)
                covered[rows] = np.isfinite(hit)
            margin = covered.copy()
            margin[p.faces[~covered[p.faces].all(axis=1)].ravel()] = False
            keep = ~margin[p.faces].all(axis=1)
            used, inverse = np.unique(p.faces[keep], return_inverse=True)
            self._select(p, used, inverse.reshape(-1, 3))
        self.parts = [p for p in self.parts if len(p.faces)]

    def _sound(self, p):
        """Leave a part Greenware will draw: no flat or repeated face, none facing against its normals.

        Sampling, welding and reduction can each leave a few, mostly slivers in rigid hardware.
        """
        points = p.points.astype(np.float32).astype(float)     # as the build stores them
        faces = distinct(p.faces).copy()
        a, b, c = points[faces].transpose(1, 0, 2)
        cross = np.cross(b - a, c - a)
        solid = np.linalg.norm(cross, axis=1) > 1e-14
        faces, cross = faces[solid], cross[solid]
        if p.normals is None:
            p.faces = faces
            return
        back = np.einsum('ij,ij->i', cross, p.normals[faces].sum(axis=1)) < 0
        faces[back] = faces[back][:, [0, 2, 1]]
        cross[back] = -cross[back]
        total = p.normals[faces].sum(axis=1)
        lean = np.einsum('ij,ij->i', cross, total)
        edge_on = np.flatnonzero(lean <= 1e-3 * np.linalg.norm(cross, axis=1) * np.linalg.norm(total, axis=1))
        if not len(edge_on):
            p.faces = faces
            return
        # A face its corners' normals cannot describe gets corners of its own, shaded flat.
        count, own = len(p.points), faces[edge_on].ravel()
        faces[edge_on] = count + np.arange(len(own)).reshape(-1, 3)
        self._select(p, np.r_[np.arange(count), own], faces)
        flat = cross[edge_on] / np.linalg.norm(cross[edge_on], axis=1)[:, None]
        p.normals = p.normals.copy()
        p.normals[count:] = np.repeat(flat, 3, axis=0)

    def _weld(self, p):
        """Join vertices that agree in place, colour, finish, weights and (closely) normal."""
        rows = [np.round(p.points, 5)]
        if p.normals is not None:
            rows.append(np.round(p.normals * 4))
        if p.colors is not None:
            rows.append(np.round(p.colors, 2))
        if p.uv0 is not None:
            rows.append(p.uv0[:, :1])
        rows += [np.round(p.weights[name], 3)[:, None] for name in sorted(p.weights)]
        _, first, inverse = np.unique(np.concatenate(rows, axis=1), axis=0, return_index=True, return_inverse=True)
        self._select(p, first, distinct(inverse.ravel()[p.faces]))

    def _reduce(self):
        poses = guide_poses(self.marks)
        requests, owners, held = [], [], {}
        for p in self.parts:
            faces = self._trim(p)
            used, inverse = np.unique(faces, return_inverse=True)
            self._select(p, used, inverse.reshape(-1, 3))
            kind = p.kind
            if kind == 'garment':
                kind = 'rigid' if p.group in RIGID else p.group
            target = TARGETS.get(kind, TARGETS[p.kind])
            if target >= 1:
                continue
            self._weld(p)
            if len(p.faces) < 48:
                continue
            table = np.zeros((len(p.points), len(JOINTS)))
            for name, share in p.weights.items():
                table[:, JOINTS.index(name)] += share
            joints = np.argsort(-table, axis=1, kind='stable')[:, :4]
            shares = np.take_along_axis(table, joints, 1)
            shares /= shares.sum(axis=1)[:, None]
            normals = p.normals
            if normals is None:
                a, b, c = p.points[p.faces].transpose(1, 0, 2)
                normals = np.zeros_like(p.points)
                np.add.at(normals, p.faces, np.cross(b - a, c - a)[:, None])
            # A vertex shared by back-to-back faces sums to nothing; its faces are held anyway.
            normals = np.where(np.linalg.norm(normals, axis=1)[:, None] > 1e-12, normals, (0., 0., 1.))
            normals = normals / np.linalg.norm(normals, axis=1)[:, None]
            bad = _flipped(p.points, normals, p.faces, joints, shares, poses)
            label = _piece_labels(p.faces, len(p.points), joints[:, 0])
            held[id(p)] = [p.faces[bad]]
            for number in np.unique(label):
                piece = p.faces[(label == number) & ~bad]
                if len(piece) < 48:
                    held[id(p)].append(piece)
                    continue
                rows, inverse = np.unique(piece, return_inverse=True)
                requests.append(dict(
                    positions=p.points[rows], indices=inverse.reshape(-1, 3), normals=normals[rows],
                    colors=None if p.colors is None else p.colors[rows], joints=joints[rows],
                    weights=shares[rows], poses=poses, fraction=target, error=ERROR,
                    local_retries=3))
                owners.append((p, rows))
        for (p, rows), (kept, faces) in zip(owners, _reduce_each(requests)):
            held[id(p)].append(rows[kept][faces])
        for p in self.parts:
            if id(p) in held:
                used, inverse = np.unique(np.concatenate(held[id(p)]), return_inverse=True)
                self._select(p, used, inverse.reshape(-1, 3))
        self.parts = [p for p in self.parts if len(p.faces)]

    def _cells(self):
        """What each part's vertices are grouped by, apart from their place."""
        keys = []
        for p in self.parts:
            table = np.stack([p.weights[name] for name in p.weights], axis=1)
            normals = p.normals if p.normals is not None else vertex_normals(p.points, p.faces)
            axis = np.abs(normals).argmax(axis=1)
            facing = 2 * axis + (normals[np.arange(len(normals)), axis] > 0)
            colour = np.round(p.colors[:, :3] ** (1 / 2.2) * 5) if p.colors is not None else np.zeros((len(p.points), 3))
            finish = p.uv0[:, 0] if p.uv0 is not None else np.zeros(len(p.points))
            keys.append(np.c_[table.argmax(axis=1), facing, colour, np.round(finish * 1000)])
        return keys

    def _cluster(self):
        """Join vertices by grid cell, with the cell sized so the whole figure meets the budget."""
        for p in self.parts:
            faces = self._trim(p)
            used, inverse = np.unique(faces, return_inverse=True)
            self._select(p, used, inverse.reshape(-1, 3))
        self.parts = [p for p in self.parts if len(p.faces)]
        keys = self._cells()

        def joined(p, key, size):
            cell = np.floor(p.points / (size * FINER.get(p.kind, 1.)))
            _, inverse = np.unique(np.c_[cell, key], axis=0, return_inverse=True)
            inverse = inverse.ravel()
            return inverse, distinct(inverse[p.faces])

        low, high = .002, .25
        for _ in range(12):
            size = np.sqrt(low * high)
            total = sum(len(joined(p, key, size)[1]) for p, key in zip(self.parts, keys))
            low, high = (size, high) if total > BUDGET[self.detail] else (low, size)
        for p, key in zip(self.parts, keys):
            inverse, faces = joined(p, key, high)
            count = np.bincount(inverse)
            mean = np.stack([np.bincount(inverse, p.points[:, k]) for k in range(3)], axis=1) / count[:, None]
            # Keep the member nearest each cell's mean, so weights and colour stay a real vertex's.
            order = np.lexsort((np.linalg.norm(p.points - mean[inverse], axis=1), inverse))
            chosen = order[np.r_[0, np.cumsum(count)[:-1]]]
            # Shade each kept vertex by its whole cell, not by the one member that stands for it.
            normals = p.normals if p.normals is not None else vertex_normals(p.points, p.faces)
            summed = np.stack([np.bincount(inverse, normals[:, k]) for k in range(3)], axis=1)
            length = np.linalg.norm(summed, axis=1)[:, None]
            used, faces = np.unique(faces, return_inverse=True)
            self._select(p, chosen[used], faces.reshape(-1, 3))
            p.normals = np.where(length[used] > 1e-9, summed[used] / np.maximum(length[used], 1e-9), normals[chosen[used]])
        self.parts = [p for p in self.parts if len(p.faces)]

    def finish(self):
        """Define the materials in use and add every queued part to the asset."""
        self._hide_covered()
        self._fold()
        if self.detail == 'web':
            self._reduce()
        elif self.detail in BUDGET:
            self._cluster()
        for p in self.parts:
            self._sound(p)
        self.parts = [p for p in self.parts if len(p.faces)]
        for name in dict.fromkeys(p.material for p in self.parts):
            self.asset.material(name, **self.materials[name])
        for p in self.parts:
            shape = mesh(p.points, p.faces, weights=p.weights, normals=p.normals, colors=p.colors,
                         uv0=p.uv0, crease_deg=p.crease_deg)
            self.asset.part(shape, on=self.on, group=p.group, material=p.material)
        for name in self.slots:
            if (self.detail != 'far' or name in TOGGLED) and any(p.group == name for p in self.parts):
                self.asset.slot(name, groups=[name])
