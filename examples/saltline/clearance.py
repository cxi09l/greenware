"""Geometric checks on the built scene: boats clear of docks and each other, plants rooted, nothing floating.

    python programs/saltline/clearance.py out/scene/saltline/saltline.scene.glb

Reads the triangles Greenware wrote, in world space, and reports
  1. boats: any triangle of a boat crossing one of a dock, crane or other boat
     (at rest and at the top and bottom of its bob), and the nearest distance in
     plan between each hull and the harbour masonry, floats and other hulls;
  2. trees: trunk and boughs crossing a building or wall above the soil, and
     whether each trunk starts on or in soil or ground;
  3. standing things: the gap under each one.
Mooring lines are meant to touch and are left out. Exits 1 on any failure.
"""
import sys

import numpy as np

from kit import lin
from layout import APRON, BERTH_OFFSET, FINGERS, PIER, SHORE, placements
from pack import read, values

ROPE = lin("#A27955")
BOB = .07
LEAFY = ("leaf", "needles", "vines", "bloom", "petal")   # foliage a trunk may grow through
TREES = ("street_pine", "kerb_pine", "pine")
STANDS = ("pine", "kerb_pine", "street_pine", "agave", "planter_box", "daffodils", "cafe_table", "lamp", "coupe",
          "truck", "pedestrian", "barista", "container", "warehouse", "harbor_block", "crane", "flowers",
          "roof_shade", "cafe", "upper_house", "townhouse", "planter_wall", "stair")


def rotation(q):
    x, y, z, w = q
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                     [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                     [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])


def load(path):
    """key -> dict(tri=(n,3,3) world triangles, mat=names per triangle, col=first corner colour). Y is up."""
    doc, binary = read(path)
    meshes = []
    for mesh in doc["meshes"]:
        tri, mat, col = [], [], []
        for part in mesh["primitives"]:
            p = values(doc, binary, part["attributes"]["POSITION"]).astype(float)
            i = values(doc, binary, part["indices"]).astype(np.int64).reshape(-1, 3)
            c = values(doc, binary, part["attributes"]["COLOR_0"]).astype(float)[:, :3]
            tri.append(p[i])
            mat += [doc["materials"][part["material"]]["name"]]*len(i)
            col.append(c[i[:, 0]])
        meshes.append((np.vstack(tri), np.array(mat), np.vstack(col)))
    out = {}
    for node in doc["nodes"]:
        tri, mat, col = meshes[node["mesh"]]
        turn = rotation(node.get("rotation", (0, 0, 0, 1)))
        out[node["name"]] = dict(tri=tri @ turn.T+np.array(node.get("translation", (0, 0, 0))), mat=mat, col=col)
    return out


def segments_hit(p, q, tri):
    """For pairs: does segment p[i]q[i] cross triangle tri[i]?"""
    d = q-p
    e1, e2 = tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0]
    h = np.cross(d, e2)
    a = np.einsum("ij,ij->i", e1, h)
    ok = np.abs(a) > 1e-10
    f = np.where(ok, 1/np.where(ok, a, 1), 0)
    s = p-tri[:, 0]
    u = f*np.einsum("ij,ij->i", s, h)
    r = np.cross(s, e1)
    v = f*np.einsum("ij,ij->i", d, r)
    t = f*np.einsum("ij,ij->i", e2, r)
    return ok & (u > 1e-6) & (v > 1e-6) & (u+v < 1-1e-6) & (t > 1e-6) & (t < 1-1e-6)


def crossings(a, b, chunk=400_000):
    """Indices into `a` of triangles that pass through some triangle of `b`."""
    if not len(a) or not len(b):
        return np.array([], int)
    lo, hi = np.minimum(a.min((0, 1)), b.min((0, 1))), np.maximum(a.max((0, 1)), b.max((0, 1)))
    amin, amax, bmin, bmax = a.min(1), a.max(1), b.min(1), b.max(1)
    # Only what lies in the overlap of the two bounding boxes can meet.
    olo, ohi = np.maximum(amin.min(0), bmin.min(0)), np.minimum(amax.max(0), bmax.max(0))
    if np.any(olo > ohi):
        return np.array([], int)
    ia = np.flatnonzero(np.all((amax >= olo) & (amin <= ohi), axis=1))
    ib = np.flatnonzero(np.all((bmax >= olo) & (bmin <= ohi), axis=1))
    if not len(ia) or not len(ib):
        return np.array([], int)
    found = []
    order = ib[np.argsort(bmin[ib, 0])]
    starts = bmin[order, 0]
    widest = (bmax[ib, 0]-bmin[ib, 0]).max()
    pairs_a, pairs_b = [], []
    count = 0

    def test():
        nonlocal pairs_a, pairs_b, count
        if not count:
            return
        i, j = np.concatenate(pairs_a), np.concatenate(pairs_b)
        hit = np.zeros(len(i), bool)
        for k in range(3):
            hit |= segments_hit(a[i, k], a[i, (k+1) % 3], b[j])
            hit |= segments_hit(b[j, k], b[j, (k+1) % 3], a[i])
        found.append(np.unique(i[hit]))
        pairs_a, pairs_b, count = [], [], 0

    for i in ia:
        first, last = np.searchsorted(starts, amin[i, 0]-widest), np.searchsorted(starts, amax[i, 0], "right")
        near = order[first:last]
        near = near[np.all((bmax[near] >= amin[i]) & (bmin[near] <= amax[i]), axis=1)]
        if len(near):
            pairs_a.append(np.full(len(near), i))
            pairs_b.append(near)
            count += len(near)
            if count > chunk:
                test()
    test()
    return np.unique(np.concatenate(found)) if found else np.array([], int)


def hull(points):
    """Convex hull in plan, counter-clockwise (monotone chain)."""
    pts = sorted(set(map(tuple, np.round(points, 3))))
    if len(pts) < 3:
        return np.array(pts)

    def half(seq):
        out = []
        for p in seq:
            while len(out) > 1 and ((out[-1][0]-out[-2][0])*(p[1]-out[-2][1])
                                    - (out[-1][1]-out[-2][1])*(p[0]-out[-2][0])) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]

    return np.array(half(pts)+half(pts[::-1]))


def gap(a, b):
    """Distance in plan between two convex polygons; negative when they overlap."""
    deepest = -np.inf
    for poly in (a, b):
        edges = np.roll(poly, -1, 0)-poly
        for e in edges:
            n = np.array((e[1], -e[0]))/(np.hypot(*e) or 1)
            pa, pb = a @ n, b @ n
            deepest = max(deepest, max(pb.min()-pa.max(), pa.min()-pb.max()))
    if deepest <= 0:
        return deepest

    def reach(points, poly):
        best = np.inf
        for i in range(len(poly)):
            s, e = poly[i], poly[(i+1) % len(poly)]
            d = e-s
            t = np.clip((points-s) @ d/(d @ d or 1), 0, 1)
            best = min(best, np.linalg.norm(points-s-t[:, None]*d, axis=1).min())
        return best

    return min(reach(a, b), reach(b, a))


def rectangle(x0, y0, x1, y1):
    """A Greenware plan rectangle as a polygon in the GLB's (x, z) plane."""
    return hull(np.array([(x0, -y0), (x1, -y0), (x1, -y1), (x0, -y1)], float))


def below(tri, x, z, top):
    """Highest point of `tri` under (x, top, z), or -inf."""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    d = (b[:, 2]-c[:, 2])*(a[:, 0]-c[:, 0])+(c[:, 0]-b[:, 0])*(a[:, 2]-c[:, 2])
    ok = np.abs(d) > 1e-9
    a, b, c, d = a[ok], b[ok], c[ok], d[ok]
    u = ((b[:, 2]-c[:, 2])*(x-c[:, 0])+(c[:, 0]-b[:, 0])*(z-c[:, 2]))/d
    v = ((c[:, 2]-a[:, 2])*(x-c[:, 0])+(a[:, 0]-c[:, 0])*(z-c[:, 2]))/d
    inside = (u >= -1e-6) & (v >= -1e-6) & (u+v <= 1+1e-6)
    y = u*a[:, 1]+v*b[:, 1]+(1-u-v)*c[:, 1]
    y = y[inside & (y <= top)]
    return y.max() if len(y) else -np.inf


def main(path):
    scene = load(path)
    program = {key: prog for prog, key, *_ in placements()}
    missing = set(program) ^ set(scene)
    if missing:
        raise SystemExit(f"the GLB does not match layout.py: {sorted(missing)[:5]}")
    failures = []

    # ---- boats
    vessels = [k for k in scene if k.startswith("vessel_")]
    docks = [k for k in scene if program[k] in ("quay", "pontoon", "crane", "container", "warehouse")]

    def solid(key):
        s = scene[key]
        rope = np.all(np.abs(s["col"]-ROPE) < .01, axis=1)
        return s["tri"][~rope & ~np.isin(s["mat"], ("halo", "shade"))]

    dock_tris = np.vstack([solid(k) for k in docks])
    hulls = {}
    for i, v in enumerate(vessels):
        tri = solid(v)
        for lift in (-BOB, 0, BOB):
            moved = tri+(0, lift, 0)
            hit = crossings(moved, dock_tris)
            if len(hit):
                failures.append(f"{v} ({program[v]}) crosses the harbour works at lift {lift}: {len(hit)} triangles, "
                                f"near {moved[hit[0]].mean(0).round(2).tolist()}")
                break
        for other in vessels[i+1:]:
            hit = crossings(tri, solid(other))
            if len(hit):
                failures.append(f"{v} crosses {other}: {len(hit)} triangles")
        hulls[v] = hull(tri.reshape(-1, 3)[:, (0, 2)])

    floats = {f"float {x}": rectangle(x-1.9, 253-14.7, x+1.9, 253+14.7) for x in FINGERS}
    masonry = dict(shore=rectangle(*SHORE), apron=rectangle(*APRON), pier=rectangle(*PIER), **floats)
    print(f"Boats: {len(vessels)}; dock triangles {len(dock_tris):,}. Nearest distance in plan, metres:")
    for v in vessels:
        nearest = min([(gap(hulls[v], poly), name) for name, poly in masonry.items()]
                      + [(gap(hulls[v], hulls[o]), o) for o in vessels if o != v])
        print(f"  {v} {program[v]:9s} {nearest[0]:6.2f}  to {nearest[1]}")
        if nearest[0] <= 0:
            failures.append(f"{v} overlaps {nearest[1]} in plan by {-nearest[0]:.2f} m")

    # ---- plants
    buildings = [k for k in scene if program[k] in
                 ("cafe", "upper_house", "townhouse", "planter_wall", "stair", "street", "lamp", "roof_shade")]
    lows = {k: (scene[k]["tri"].min((0, 1)), scene[k]["tri"].max((0, 1))) for k in scene}

    def around(key, others, margin=.3):
        lo, hi = lows[key]
        picked = []
        for o in others:
            if o == key:
                continue
            a, b = lows[o]
            if np.all(a <= hi+margin) and np.all(b >= lo-margin):
                t = scene[o]["tri"][~np.isin(scene[o]["mat"], LEAFY)]
                picked.append(t[np.all((t.max(1) >= lo-margin) & (t.min(1) <= hi+margin), axis=1)])
        return np.vstack(picked) if picked else np.zeros((0, 3, 3))

    print("Trees:")
    for key in (k for k in scene if program[k] in TREES):
        s = scene[key]
        wood = s["tri"][s["mat"] == "bark"]
        origin = dict((k, at) for _, k, at, *_ in placements())[key]
        base = origin[2]
        aloft = wood[wood.min(1)[:, 1] > base+.12]
        host = around(key, buildings)
        hit = crossings(aloft, host)
        ground = np.vstack([host, s["tri"][np.isin(s["mat"], ("stone", "bark"))]])
        under = below(host, origin[0], -origin[1], base+.25) if len(host) else -np.inf
        bed = below(ground, origin[0], -origin[1], base+.25)
        rooted = max(under, bed)
        print(f"  {key:12s} trunk base {base:7.2f}  soil or ground under it {rooted:7.2f}  "
              f"wood crossing buildings {len(hit)}")
        if len(hit):
            where = aloft[hit].reshape(-1, 3)
            failures.append(f"{key}: {len(hit)} wood triangles cross a building near {where.mean(0).round(2).tolist()}")
        if not rooted > base-.3:
            failures.append(f"{key}: nothing under the trunk base")

    # ---- standing things
    everything = list(scene)
    print("Gaps under standing things over 4 cm:")
    worst = []
    for key in (k for k in scene if program[k] in STANDS):
        tri = scene[key]["tri"]
        pts = tri[scene[key]["mat"] != "shade"].reshape(-1, 3) if (scene[key]["mat"] != "shade").any() else tri.reshape(-1, 3)
        foot = pts[:, 1].min()
        sole = pts[pts[:, 1] < foot+.03]
        sole = sole[::max(1, len(sole)//24)]
        host = around(key, everything, .5)
        # Held if its lower part (for a hung box, its brackets) passes into something, or something is just under it.
        tri = scene[key]["tri"]
        hold = tri[scene[key]["mat"] == "iron"] if program[key] == "flowers" else np.zeros((0, 3, 3))
        low = np.vstack([tri[tri.min(1)[:, 1] < foot+.35], hold])
        if key.startswith("corner_"):
            low = tri  # growth rooted in the café bed: held anywhere it grows over the coping
        if len(host) and len(crossings(low, host)):
            least = 0.
        else:
            gaps = [foot-below(host, x, z, foot+.3) for x, _, z in sole]
            least = min(gaps) if gaps else np.inf
        if least > .04:
            worst.append((least, key))
    for least, key in sorted(worst, reverse=True):
        print(f"  {key:20s} {program[key]:12s} {least:7.3f}")
        failures.append(f"{key} floats {least:.3f} m above what is under it")
    if not worst:
        print("  none")

    print(f"\n{len(failures)} failures")
    for f in failures:
        print("  "+f)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
