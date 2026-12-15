"""Smooth skin weights (M2-01, a proposal): bounded biharmonic weights from libigl, solved along the surface.

The groups asked to be smooth are solved together as one surface: their stored vertices (32-bit, as the GLB holds
them) welded where they are exactly equal, then split into pieces that share no edge. On each piece, a vertex is
held to its nearest bone (weight 1 there) where it is clear of the bone's neighbours: outside the blend bands of the
joints along its chain (the joint-planes rule's bands, a quarter of the shorter bone's length either side of where a
bone carries on from its parent), and with every other bone, one it does not chain with, at least RATIO times as far
or GAP of its own bone's length further. So a free band lies wherever two bones' held regions would meet: at a knee,
at a branch (the hips and both thighs), and between the legs. A bone of length 0 holds no vertex. Between the held
vertices, igl.bbw solves weights that are smooth along the surface, each between 0 and 1; it runs once more with one
more round, and unless that moves no weight past SETTLED, holds each held vertex on its bone and keeps every weight
within 0 and 1, the build is refused. A piece holding one bone takes it alone; a piece that holds none keeps the
joint-planes rule.

Weights respect the skeleton, as a graph (a sibling, through the shared parent, is two steps). From each vertex's
leading bone, a weight under TRIM from a bone not next to it fades to nothing, smoothly (from half of TRIM to TRIM),
so no seam opens where it ends; a larger one more than REACH steps away is kept, never cut, and counted in the
sidecar, and the build warns. Then each weight is rounded to a step of 1/10,000, and the four largest are kept as
whole 255ths summing to 255, as the joint-planes rule stores them.

Measured on this feature's skier (M2-01): the solve is bit-for-bit the same in two processes and with one thread or
eight, and under the first hold rule its stored joints and weights had the same digest on this Windows PC and the
Linux hub (scripts/skin_digest.py, 12 December 2026). Another machine's solver may differ in its last bits, which the
rounding absorbs unless a weight falls within those bits of a step's edge: under this rule the nearest is 4.9e-8 away
on the skier and 2.7e-9 on the torso (tests/fixtures/skin_torso.gw.py). Tetrahedra
(fTetWild, through pytetwild) were measured too and not taken: they gave a different mesh on each run, even on one
thread, so their weights could not be the same bytes twice.
"""
from __future__ import annotations

import numpy as np

SOLVER = "bbw-surface-1"
STEP = 1e-4  # each weight is rounded to this before the cut to four
RATIO = 3.0  # a vertex is held to its nearest bone where every bone it does not chain with is 3 times as far,
GAP = 0.25  # or further than it by a quarter of the nearest bone's length
REACH = 2  # steps in the skeleton (a sibling through the shared parent is two) from a vertex's leading bone
TRIM = 0.02  # a weight under this share of a vertex's, from a bone not next to its leading one, fades away
MAX_ITER = 100  # igl.bbw's active-set iterations, fixed
SETTLED = 1e-5  # a solve with one more round may move no weight further than this: else it had not settled


def libigl(*, transfer=False):
    """igl, or a refusal with the command that installs it into this Python."""
    import sys

    from greenware.errors import GreenwareError

    try:
        import igl
    except ImportError:
        if transfer:
            raise GreenwareError(
                "MISSING_PACKAGE",
                "Garment weight transfer with skin(over=...) needs libigl (Greenware's optional extra 'skin').",
                f'Run uv pip install --python "{sys.executable}" "libigl>=2.6" and build again, or remove the '
                'skin(over=...) and any skin(smooth=True) calls to keep the joint-planes rule.') from None
        raise GreenwareError(
            "MISSING_PACKAGE",
            "smooth skin weights, skin(smooth=True), need libigl (Greenware's optional extra 'skin'), which is not "
            "installed here",
            f'install it into the Python that runs Greenware: uv pip install --python "{sys.executable}" '
            '"libigl>=2.6", then build again; or take smooth=True out to keep the joint-planes rule') from None
    return igl


class Skeleton:
    """The bones as the solve sees them, in the asset's frame at rest."""

    def __init__(self, record) -> None:
        from greenware.author.bones import BLEND
        from greenware.draw.bones import bone_frames

        bones = record.bones or []
        frames = bone_frames(record)
        index = {b.name: i for i, b in enumerate(bones)}
        self.names = [b.name for b in bones]
        self.n = len(bones)
        self.head = np.array([frames[b.name][:3, 3] for b in bones], np.float64)
        self.dir = np.array([frames[b.name][:3, 2] for b in bones], np.float64)
        self.length = np.array([float(b.length) for b in bones], np.float64)
        self.parent = [index[b.on] if b.on else -1 for b in bones]
        # A chain: a bone that starts at its parent's tail and carries on from it (a knee, the spine on the hips).
        self.chain = np.zeros((self.n, self.n), dtype=bool)
        for i, p in enumerate(self.parent):
            if p >= 0 and self.length[p] > 0:
                tail = self.head[p] + self.dir[p] * self.length[p]
                if float(np.abs(self.head[i] - tail).max()) < 1e-9 and float(self.dir[p] @ self.dir[i]) > -0.999:
                    self.chain[i, p] = self.chain[p, i] = True

        def width(a: int, b: int) -> float:
            lengths = [x for x in (self.length[a], self.length[b]) if x > 0]
            return BLEND * min(lengths) if lengths else 0.0

        kids: dict[int, list[int]] = {i: [] for i in range(self.n)}
        for i, p in enumerate(self.parent):
            if p >= 0:
                kids[p].append(i)
        self.head_band = np.array([width(i, p) if p >= 0 else 0.0 for i, p in enumerate(self.parent)])
        self.tail_band = np.array([max([width(i, c) for c in kids[i] if self.chain[i, c]], default=0.0)
                                   for i in range(self.n)])
        # Steps between bones in the skeleton, as a graph: a sibling, through the shared parent, is two.
        self.steps = np.full((self.n, self.n), self.n + 1, dtype=np.int64)
        for i in range(self.n):
            self.steps[i, i] = 0
            frontier, k = [i], 0
            while frontier:
                k += 1
                nxt = []
                for a in frontier:
                    for b in [self.parent[a]] + kids[a]:
                        if b >= 0 and self.steps[i, b] > k:
                            self.steps[i, b] = k
                            nxt.append(b)
                frontier = nxt

    def distances(self, pos: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(points, bones): each point's distance from each bone of length more than 0 (others: infinity), and how
        far along the bone its nearest place is, in metres from the head. Element by element, so every machine gives
        the same bits."""
        dist = np.full((len(pos), self.n), np.inf)
        along = np.zeros((len(pos), self.n))
        for i in range(self.n):
            if self.length[i] <= 0:
                continue
            h, d = self.head[i], self.dir[i]
            rx, ry, rz = pos[:, 0] - h[0], pos[:, 1] - h[1], pos[:, 2] - h[2]
            a = np.clip(rx * d[0] + ry * d[1] + rz * d[2], 0.0, self.length[i])
            ox, oy, oz = rx - a * d[0], ry - a * d[1], rz - a * d[2]
            dist[:, i] = np.sqrt(ox * ox + oy * oy + oz * oz)
            along[:, i] = a
        return dist, along

    def held(self, dist: np.ndarray, along: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Each point's nearest bone (ties to the earlier bone; -1 for none), and whether the solve holds it there:
        outside the free bands of that bone's joints along a chain, and with every other bone it does not chain with
        at least RATIO times as far or GAP of the bone's length further, so a free band lies wherever two bones'
        regions meet, at a branch too (the hips and both thighs) and between the legs."""
        which = np.where(np.isfinite(dist).any(axis=1), dist.argmin(axis=1), -1)
        w = np.where(which >= 0, which, 0)
        rows = np.arange(len(dist))
        near = dist[rows, w]
        other = np.where(self.chain[w] | (np.arange(self.n)[None, :] == w[:, None]), np.inf, dist)
        a = along[rows, w]
        apart = other.min(axis=1)
        clear = (apart >= RATIO * near) | (apart - near >= GAP * self.length[w])
        return which, ((which >= 0) & clear & (a >= self.head_band[w])
                       & (a <= self.length[w] - self.tail_band[w]))


def solve(record, positions: np.ndarray, triangles: np.ndarray) -> tuple[np.ndarray, np.ndarray, dict]:
    """Smooth weights (n, bones) for these points, the asset's stored vertices, with their triangles; whether each
    point keeps the joint-planes rule (its piece held no bone); and what was done, for the sidecar: with `far`, the
    points that lean more than TRIM beyond REACH of their leading bone, and so kept that weight."""
    from greenware.errors import GreenwareError

    igl = libigl()
    sk = Skeleton(record)
    pos = np.asarray(positions, np.float64)
    welded, back = np.unique(pos, axis=0, return_inverse=True)
    back = back.reshape(-1)
    tri = back[np.asarray(triangles, np.int64).reshape(-1, 3)]
    tri = tri[(tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])]
    piece = _pieces(len(welded), tri)
    which, held = sk.held(*sk.distances(welded))
    W = np.zeros((len(welded), sk.n))
    keep_rule = np.zeros(len(welded), dtype=bool)
    counts = {"pieces": int(piece.max()) + 1 if len(piece) else 0, "joint_planes_pieces": 0, "held": int(held.sum())}
    for c in range(counts["pieces"]):
        vs = np.flatnonzero(piece == c)
        hv = vs[held[vs]]
        bones = sorted({int(x) for x in which[hv]})
        if not bones:
            keep_rule[vs] = True
            counts["joint_planes_pieces"] += 1
            continue
        if len(bones) == 1:
            W[vs, bones[0]] = 1.0
            continue
        local = np.full(len(welded), -1, dtype=np.int64)
        local[vs] = np.arange(len(vs))
        ft = local[tri[np.all(local[tri] >= 0, axis=1)]]
        b = local[hv]
        bc = (which[hv][:, None] == np.asarray(bones)[None, :]).astype(np.float64)
        x, y, z = np.round(welded[vs].mean(axis=0), 3) + 0.0
        where = f"a piece of {len(vs)} vertices near ({x:g}, {y:g}, {z:g})"
        try:
            got = igl.bbw(welded[vs], ft, b, bc, partition_unity=False, max_iter=MAX_ITER)
            again = igl.bbw(welded[vs], ft, b, bc, partition_unity=False, max_iter=MAX_ITER + 1)
        except RuntimeError as e:
            raise GreenwareError("SKIN_FAILED", f"smooth weights could not be solved on {where}: {e}",
                                 "make that piece one closed surface, or weight its group rigid on one bone") from None
        moved = float(np.abs(again - got).max())
        off = float(np.abs(got[b] - bc).max())
        if got.min() < -1e-6 or got.max() > 1.0 + 1e-6 or off > 1e-6 or moved > SETTLED:
            raise GreenwareError(
                "SKIN_FAILED", f"smooth weights did not settle on {where}: after {MAX_ITER} rounds one more round "
                f"moved a weight {moved:.2g}, a held vertex is {off:.2g} off its bone, and the weights run from "
                f"{got.min():.3g} to {got.max():.3g}", "give that piece more even triangles, or weight its group "
                "rigid on one bone")
        W[np.ix_(vs, bones)] = got
    # Lean on bones near the leading one. A weight from a bone not next to it in the skeleton is trimmed when it is
    # under TRIM; past REACH steps, a larger one is kept, counted, and warned about, never trimmed.
    W = np.clip(W, 0.0, 1.0)
    lead = W.argmax(axis=1)
    steps = sk.steps[lead]
    beyond = steps > REACH
    total = np.maximum(W.sum(axis=1), 1e-30)
    small = W < TRIM * total[:, None]
    far = (beyond & ~small).any(axis=1) & ~keep_rule
    share = np.where(beyond & ~small, W, 0.0).sum(axis=1) / total
    x = np.clip((W / (TRIM * total[:, None]) - 0.5) * 2.0, 0.0, 1.0)  # 0 at half of TRIM, 1 at TRIM, smoothly
    W = np.where(steps >= 2, W * x * x * (3.0 - 2.0 * x), W)
    W = np.round(W / STEP) * STEP
    empty = (W.sum(axis=1) <= 0) & ~keep_rule
    W[np.flatnonzero(empty), lead[empty]] = 1.0
    return W[back], keep_rule[back], {**counts, "far": far[back], "far_share": share[back]}


def _pieces(n: int, tri: np.ndarray) -> np.ndarray:
    """Each vertex's piece: vertices joined by triangle edges share one, numbered in order of their first vertex."""
    parent = np.arange(n)

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = int(parent[a])
        return a

    for a, b in np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]]]):
        ra, rb = find(int(a)), find(int(b))
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    roots = np.array([find(i) for i in range(n)])
    _, first = np.unique(roots, return_inverse=True)
    return first.reshape(-1)
