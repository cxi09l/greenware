"""Correspondences for a saved rig, in its local rest frame. No mutation of the Blender scene."""
from collections import defaultdict
from math import isfinite
from struct import pack, unpack

from mathutils import Vector, geometry
from mathutils.bvhtree import BVHTree


def weights(obj):
    groups = [g.name for g in obj.vertex_groups]
    return [{groups[g.group]: g.weight for g in v.groups} for v in obj.data.vertices]


def _parts(mesh, side, records):
    """Group triangles by the author's part, even where several share a material or a bone."""
    part = side.get("values", {}).get("part", {})
    attr = mesh.attributes.get(f"UV{part.get('set')}")
    if attr is None or part.get("channel") not in ("x", "y"):
        raise ValueError("Keep the part value in both bundles to match painted vertices")
    channel = int(part["channel"] == "y")
    ids = attr[2]
    indices = mesh.attributes[".corner_vert"][2]
    uv = mesh.attributes.get("UV0")
    groups, identity, tex = defaultdict(list), {}, {}
    for start in mesh.loop_starts:
        face = tuple(indices[start:start + 3])
        key = ids[2 * start + channel]
        if (not key.is_integer() or int(key) not in records or len(face) != 3
                or any(ids[2 * j + channel] != key for j in range(start, start + 3))):
            raise ValueError("A face does not identify one part. Rebuild the original and revised bundles.")
        for loop, v in enumerate(face, start):
            if identity.setdefault(v, key) != key:
                raise ValueError("A vertex belongs to two parts. Keep seams between parts.")
            if uv:
                tex[v] = tuple(uv[2][2 * loop:2 * loop + 2])
        groups[int(key)].append(face)
    if len(identity) != mesh.counts[0]:
        raise ValueError("Remove loose vertices before transferring weights")
    result = defaultdict(list)
    for number, faces in sorted(groups.items()):
        record = records[number]
        key = ("key", record["key"]) if record.get("key") else (
            "part", record["group"], record.get("bone"), record.get("material"), record["shape"]["kind"])
        verts = sorted({v for face in faces for v in face})
        local = {v: i for i, v in enumerate(verts)}
        topology = [tuple(local[v] for v in face) for face in faces]
        result[key].append((record, verts, topology))
    return result, tex


def _single(value):
    return unpack("f", pack("f", value))[0]


def _project(pos, nearest, triangles, previous, tree):
    point, _, index, distance = tree.find_nearest(pos)
    if point is None or not isfinite(distance):
        raise ValueError("No usable surface on this part. Restore its original triangles.")
    tri = triangles[index]
    corners = [nearest[i] for i in tri]
    factors = geometry.barycentric_transform(point, *corners, Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1)))
    if not all(isfinite(f) for f in factors):
        raise ValueError("Degenerate source triangle in the weight transfer")
    factors = [max(0., min(1., f)) for f in factors]
    scale = sum(factors)
    if not scale:
        raise ValueError("Invalid source weights at the projected point")
    new = defaultdict(float)
    for i, factor in zip(tri, factors):
        for group, w in previous[i].items():
            new[group] += w * factor / scale
    return {g: _single(w) for g, w in new.items() if w > 0}, distance


def _exact_positions(src, dst, ix, jx, tex_a, tex_b):
    """Count both sides before matching. Consuming one side must never manufacture uniqueness."""
    def buckets(vertices, indices, texture):
        pos, seams = defaultdict(list), defaultdict(list)
        for i in indices:
            p = tuple(vertices[i])
            pos[p].append(i)
            seams[p, texture.get(i)].append(i)
        return pos, seams

    a, u = buckets(src, ix, tex_a)
    b, v = buckets(dst, jx, tex_b)
    result = {}
    for j in jx:
        p = tuple(dst[j])
        seam = p, tex_b.get(j)
        if len(a[p]) == len(b[p]) == 1:
            result[j] = a[p][0]
        elif len(u[seam]) == len(v[seam]) == 1:
            result[j] = u[seam][0]
    return result


def plan(before, after, old, new, records, paint):
    """Keep authored identities for stable procedural surfaces, then exact rest positions at seams.
    All other assignments require an artist's decision, even if the old paint was uniform."""
    a, tex_a = _parts(before, old, records[0])
    b, tex_b = _parts(after, new, records[1])
    if set(a) != set(b) or any(len(a[k]) != len(b[k]) for k in a):
        raise ValueError("A painted part was added, removed or renamed. Keep its group, bone and key, "
                         "or import this new outfit separately.")
    coords = []
    for mesh in (before, after):
        data = mesh.attributes["position"][2]
        coords.append([Vector(data[i:i + 3]) for i in range(0, len(data), 3)])
    src, dst = coords
    result = [None] * len(dst)
    affected, used = [], set()
    changed_indices = len(src) != len(dst)
    worst = 0.
    for key in a:
        unique = len(a[key]) == 1
        for (left, ix, t1), (right, jx, t2) in zip(a[key], b[key]):
            kind = left["shape"]["kind"]
            stable = (unique and kind == right["shape"]["kind"] and kind in {
                "sphere", "box", "tube", "capsule", "cone", "cylinder", "torus"
            })
            if t1 == t2 and (stable or all(tuple(src[i]) == tuple(dst[j]) and tex_a.get(i) == tex_b.get(j)
                                            for i, j in zip(ix, jx))):
                changed_indices |= ix != jx
                for i, j in zip(ix, jx):
                    result[j] = paint[i]
                used.update(ix)
                continue
            matched = _exact_positions(src, dst, ix, jx, tex_a, tex_b)
            tree = None
            for j in jx:
                changed_indices |= matched.get(j) != j
                if j in matched:
                    i = matched[j]
                    result[j] = paint[i]
                    used.add(i)
                    continue
                if tree is None:
                    surface = [src[i] for i in ix]
                    triangles = [(x, y, z) for x, y, z in t1 if
                                 (surface[y] - surface[x]).cross(surface[z] - surface[x]).length_squared > 0]
                    if not triangles:
                        raise ValueError("Cannot project onto a part made only of degenerate triangles")
                    tree = BVHTree.FromPolygons(surface, triangles, all_triangles=True)
                    previous = [paint[i] for i in ix]
                result[j], distance = _project(dst[j], surface, triangles, previous, tree)
                affected.append(j)
                worst = max(worst, distance)
    if any(row is None for row in result):
        raise ValueError("Cannot match every revised vertex to its painted part")
    return result, {"exact": len(result) - len(affected), "affected": sorted(affected),
                    "changed_indices": changed_indices,
                    "unmatched_original": sorted(set(range(len(src))) - used),
                    "proposed": {str(j): result[j] for j in sorted(affected)}, "furthest_m": worst}
