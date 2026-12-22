"""Fitted mesh wardrobe for the two Saltline humanoids.

The records contain garment geometry and surface colours in figure coordinates,
+Z up, front -Y, metres. Editable material choices live here, with the two fits the
records need on this rig: covered skin drawn in beneath them, and painted nails laid
on the built fingers.
"""
from base64 import b32decode
from functools import lru_cache
import zlib

import numpy as np
from scipy.spatial import cKDTree
from hand import hand
from outfits import _bind
from refit import refit
from trousers import trousers

DECODE = bytes.maketrans(b'0123456789!#$%&()*+,-./:;<>?@[]^',
                         b'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567')
COBALT = {
    '#af2823': '#194fd6',
    '#b72925': '#245de2',
    '#bb3027': '#2c65e6',
    '#7d1a1e': '#14368f',
    '#62161c': '#0d235f',
    '#dc503a': '#3f87ff',
}


def garment_mesh(count, payload):
    raw = zlib.decompress(b32decode(payload.encode('ascii').translate(DECODE)))
    points = np.frombuffer(raw, dtype='<f4', count=count * 3).reshape(-1, 3)
    values = np.frombuffer(raw, dtype='<f4', count=count * 6, offset=count * 12).reshape(-1, 6)
    faces = np.frombuffer(raw, dtype='<u4', offset=count * 36).reshape(-1, 3)

    # Reduction can leave collapsed or repeated faces. Keep the surviving order.
    p, q, r = points[faces].astype(float).transpose(1, 0, 2)
    faces = faces[np.linalg.norm(np.cross(q - p, r - p), axis=1) > 1e-11]
    _, keep = np.unique(np.sort(faces, axis=1), axis=0, return_index=True)
    faces = faces[np.sort(keep)]
    used, inverse = np.unique(faces, return_inverse=True)
    faces = inverse.reshape(-1, 3)
    points = points[used].astype(float)
    normals, colors = values[used, :3], np.clip(values[used, 3:], 0, 1)

    # The original shading survives where its normals agree with the reduced
    # surface. Reconstruct normals otherwise, retaining hard material boundaries.
    p, q, r = points[faces].transpose(1, 0, 2)
    surface = np.cross(q - p, r - p)
    shade = normals[faces].sum(axis=1)
    scale = np.linalg.norm(surface, axis=1) * np.linalg.norm(shade, axis=1)
    if np.any(np.einsum('ij,ij->i', surface, shade) <= .045 * scale):
        normals = None
    return points, faces, normals, colors


# Linings that crossed their shells when posed: slot, lining colour, shell colour, clearance (mm).
LININGS = {'afterglow': (('jacket', '#39132a', '#c92466', 6.), ('sleeves', '#39132a', '#c92466', 6.))}
# Shirts that showed through the edges of the layer over them: slot, the slot over it, how far the
# shirt draws back at an edge and how far from the edge that fades out (mm).
UNDER_RIM = {'redline': (('base_layer', 'jacket', 4., 35.),)}


def records(subject):
    if subject == 'redline':
        from redline_clothing import PIECES
    else:
        from afterglow_clothing import PIECES
    return PIECES


def _vertex_normals(points, faces):
    a, b, c = points[faces].transpose(1, 0, 2)
    face = np.cross(b - a, c - a)
    total = np.zeros_like(points)
    for corner in range(3):
        np.add.at(total, faces[:, corner], face)
    return total / np.maximum(np.linalg.norm(total, axis=1), 1e-12)[:, None]


def _inward(points, normals, faces, chosen, triangles, margin, reach, rings):
    """How far each point must move against its normal to lie `margin` (mm) inside the triangles.

    Each chosen point looks along its normal; a triangle within `reach` behind it, or closer in
    front than the margin, moves it. The move eases out over `rings` rings of neighbours.
    """
    low, high = points[chosen].min(0) - reach, points[chosen].max(0) + reach
    near = np.all((triangles.max(1) >= low) & (triangles.min(1) <= high), axis=1)
    triangles = triangles[near]
    move = np.zeros(len(points))
    if not len(triangles):
        return move
    centres = triangles.mean(1)
    radius = np.linalg.norm(triangles - centres[:, None], axis=2).max(1)
    for i, point, normal in zip(np.flatnonzero(chosen), points[chosen], normals[chosen]):
        rel = centres - point
        along = rel @ normal
        away = np.linalg.norm(rel - along[:, None] * normal, axis=1)
        t = triangles[(away <= radius) & (np.abs(along) <= reach + radius)]
        e1, e2 = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
        h = np.cross(normal, e2)
        det = np.einsum('ij,ij->i', e1, h)
        ok = np.abs(det) > 1e-9
        t, e1, e2, h, det = t[ok], e1[ok], e2[ok], h[ok], det[ok]
        start = point - reach * normal - t[:, 0]
        u = np.einsum('ij,ij->i', start, h) / det
        across = np.cross(start, e1)
        v = across @ normal / det
        depth = np.einsum('ij,ij->i', e2, across) / det - reach
        hit = (u >= 0) & (v >= 0) & (u + v <= 1) & (depth >= -reach) & (depth < margin)
        if hit.any():
            move[i] = margin - depth[hit].min()
    edges = faces[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    edges = np.concatenate([edges, edges[:, ::-1]])
    count = np.maximum(np.bincount(edges[:, 0], minlength=len(points)), 1)
    eased = move
    for _ in range(rings):
        around = np.bincount(edges[:, 0], weights=eased[edges[:, 1]], minlength=len(points)) / count
        eased = np.maximum(move, around)
    return eased


def _rim(pieces):
    """Points on the open edges of the pieces (mm): armholes, collar, front and hem."""
    points = np.concatenate([p[2] for p in pieces]) * 1000
    offsets = np.cumsum([0] + [len(p[2]) for p in pieces[:-1]])
    faces = np.concatenate([p[3] + at for p, at in zip(pieces, offsets)])
    unique, place = np.unique(np.round(points, 1), axis=0, return_inverse=True)
    edges = np.sort(place.ravel()[faces][:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1)
    edges, count = np.unique(edges, axis=0, return_counts=True)
    return unique[np.unique(edges[count == 1])]


@lru_cache(maxsize=None)
def garments(subject):
    """The fitted pieces as (slot, style, points, faces, normals, colors, bound), in metres.

    `bound` is where each point's skin weights are read. Layers that crossed their neighbours in
    a pose are moved apart here: see LININGS and UNDER_RIM.
    """
    pieces = []
    for slot, style, count, payload in records(subject):
        points, faces, normals, colors = garment_mesh(count, payload)
        pieces.append([slot, style, points, faces, normals, colors, points])
    if subject == 'afterglow':
        refit(pieces)

    def chosen(slot, colour=None):
        return [p for p in pieces if p[0] == slot and len(p[3]) and colour in (None, p[1][0])]

    def normals_of(piece):
        return piece[4] if piece[4] is not None else _vertex_normals(piece[2], piece[3])

    # A lining goes inside its shell and takes the shell's weights, so the two bend together.
    for slot, lining, shell, clearance in LININGS.get(subject, ()):
        over = chosen(slot, shell)
        surface = np.concatenate([p[2] for p in over]) * 1000
        outward = np.concatenate([normals_of(p) for p in over])
        triangles = np.concatenate([p[2][p[3]] for p in over]) * 1000
        tree = cKDTree(surface)
        for piece in chosen(slot, lining):
            points = piece[2] * 1000
            distance, nearest = tree.query(points)
            # One sense for the whole piece: judged point by point, a folded shell turns some
            # normals round and pushes the lining out through it.
            normals = normals_of(piece)
            normals = normals * np.sign(np.median((normals * outward[nearest]).sum(1)))
            near = distance < 25.
            # Never further than the clearance itself: deeper would take it through an inner panel.
            move = np.minimum(_inward(points, normals, piece[3], near, triangles, clearance, 12., 3), clearance)
            piece[2] = (points - normals * move[:, None]) * .001
            piece[6] = np.where(near[:, None], surface[nearest] * .001, piece[2])
    # A shirt draws back under the open edges of what is worn over it. Every piece of the shirt
    # moves by the same field, so its stripes and trims stay on top of it.
    for slot, over, depth, reach in UNDER_RIM.get(subject, ()):
        rim = cKDTree(_rim(chosen(over)))
        cloth = max(chosen(slot), key=lambda p: len(p[2]))
        tree, direction = cKDTree(cloth[2] * 1000), normals_of(cloth)
        for piece in chosen(slot):
            points = piece[2] * 1000
            share = np.clip(1 - rim.query(points)[0] / reach, 0, 1)
            inward = direction[tree.query(points, k=6)[1]].mean(axis=1)
            inward /= np.maximum(np.linalg.norm(inward, axis=1), 1e-9)[:, None]
            piece[2] = (points - inward * (depth * share * share * (3 - 2 * share))[:, None]) * .001
            piece[6] = piece[2]
    return pieces


def tuck(body, faces, covered, subject, marks, margin=4.0, reach=30.0, rings=12):
    """Draw covered skin (design mm) at least `margin` inside the clothes over it.

    The move eases out over `rings` rings of neighbours, so the skin meets an open neckline or
    lapel in a smooth line rather than a row of teeth.
    """
    normals = _vertex_normals(body, faces)
    triangles = np.concatenate([p[2][p[3]] for p in garments(subject)]) * 1000
    move = _inward(body, normals, faces, covered, triangles, margin, reach, rings)
    return body - normals * move[:, None]


def fingernails(marks):
    """The nails of the built hands, as (bone, points in mm, faces) for each side."""
    out = []
    for sign, side in ((1, 'left_'), (-1, 'right_')):
        points, faces = [], []

        class Nails:
            def sample_surface(self, group, q, f):
                if group != 'nails':
                    return
                base = sum(map(len, points))
                points.append(q * .84 * np.array([sign, 1, 1]) + marks[side + 'hand'])
                faces.extend((a + base, c + base, b + base) if sign < 0 else (a + base, b + base, c + base)
                             for a, b, c in f)
        hand(Nails(), 0, .12, 0)
        out.append((side + 'hand', np.vstack(points), np.asarray(faces)))
    return out


def add_trousers(pieces, body, body_faces, marks):
    """Put Afterglow's trousers on: the belt moves out over them, and her loose straps come off."""
    under = [(p * 1000, f) for slot, _, p, f, *_ in pieces if slot == 'base_layer' and len(p) > 5000]
    made = trousers([(body, body_faces), *under], marks)
    cloth = np.concatenate([p for style, p, f, n in made[:2]])
    outward = np.concatenate([n for style, p, f, n in made[:2]])
    gap = np.einsum('ij,ij->i', cloth - body[cKDTree(body).query(cloth)[1]], outward)
    tree = cKDTree(cloth)
    kept = []
    for slot, style, points, faces, normals, colors, bound in pieces:
        if slot == 'straps':
            continue
        if slot == 'belt':
            _, near = tree.query(points * 1000, k=12)
            way = outward[near].mean(axis=1)
            way /= np.maximum(np.linalg.norm(way, axis=1), 1e-9)[:, None]
            points = points + way * (np.clip(gap[near].mean(axis=1), 0, 14) * .001)[:, None]
        kept.append((slot, style, points, faces, normals, colors, bound))
    return kept + [('trousers', style, p * .001, f, n, None, p * .001) for style, p, f, n in made]


def dress_fitted(surfaces, marks, subject, colorway, body, body_faces):
    materials = {}
    slots = set()
    pieces = garments(subject)
    if subject == 'afterglow':
        pieces = add_trousers(pieces, body, body_faces, marks)
    for slot, style, points, faces, normals, colors, bound in pieces:
        base, rough, metal, glow, intensity, two_sided = style
        if colorway == 'cobalt':
            base = COBALT.get(base, base)
        if style not in materials:
            name = f'garment_{len(materials)}'
            materials[style] = name
            options = dict(base_color=base, roughness=rough, metallic=metal,
                           double_sided=two_sided)
            if glow and glow != '#000000':
                options.update(glow=glow, glow_strength=intensity)
            surfaces.material(name, **options)
        if not len(faces):
            continue
        if subject == 'afterglow' and np.abs(points[:, 0]).min() * 1000 > marks['left_hand'][0] + 60:
            # Recorded nails that float above these curled fingers: use the hands' own, in the
            # glove slot so they close with the fingers.
            for bone, q, f in fingernails(marks):
                surfaces.part('gloves', materials[style], (q - marks['hips']) * .001, f, crease_deg=50,
                              weights={bone: np.ones(len(q))}, kind='garment')
            slots.add('gloves')
            continue
        surfaces.part(slot, materials[style], points - marks['hips'] * .001, faces, normals=normals,
                      crease_deg=34, colors=colors, kind='garment',
                      weights=_bind(bound * 1000, marks, follow_head=slot == 'base_layer'))
        slots.add(slot)
    for slot in sorted(slots):
        surfaces.slot(slot)
