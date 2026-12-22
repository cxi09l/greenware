"""What the player can never make out, found so `pack.py` can leave it out.

Two tests, both on whole pieces as Greenware made them:
  - detail: a piece whose face is narrower than about a pixel from the nearest
    place it can be seen from;
  - buried: a triangle lying wholly inside another closed, opaque box of the
    same asset.

Coordinates here are the GLB's (+Y up): a layout point (x, y, z) is (x, z, -y).
"""
import numpy as np

from layout import CURB, END, FAR_CURB, fall, swing

# Nearer edge of each distance band, in metres; band 0 keeps everything.
BANDS = (0., 16., 34., 70., 150.)
# A face this wide per metre of distance is about three quarters of a pixel at 1080p.
SOLID_WIDTH, LEAF_WIDTH = .0007, .0003
LEAVES = ("leaf", "petal")          # many together still read, so they are kept further
CARDS = ("needles", "vines", "bloom", "shade", "halo", "glazing", "lit", "road")


def viewpoints():
    """Eye positions: both pavements and the road down the street, the quay, and the fixed cameras."""
    found = []
    for y in np.arange(-13., END+30, 3.):
        for u in (-2.6, CURB, (CURB+FAR_CURB)/2, FAR_CURB+1.):
            found.append((u+swing(y), fall(y)+1.7, -y))
    for x in np.arange(-60., 61., 6.):
        found.append((x, fall(END+25)+1.7, -(END+29.)))
    # The café landing, and the product cameras that stand off the walkable ground.
    found += [(-3.4, 3.4, -7.4), (52., -24.25, -345.), (16.5, -9.5, -88.), (40., -10., -150.)]
    return np.array(found, float)


def box_distance(points, lo, hi):
    """From the nearest of `points` to the box between `lo` and `hi`."""
    gap = np.maximum(np.maximum(lo-points, points-hi), 0)
    return float(np.sqrt((gap*gap).sum(1).min()))


def band(distance):
    return max(i for i, near in enumerate(BANDS) if distance >= near)


def pieces(positions, triangles):
    """A label per triangle: triangles sharing a corner position belong to one piece."""
    _, point = np.unique(np.round(positions*20000).astype(np.int64), axis=0, return_inverse=True)
    point = point.reshape(-1)
    parent = np.arange(point.max()+1)
    corners = point[triangles]
    while True:
        low = parent[corners].min(1)
        before = parent.copy()
        for k in range(3):
            np.minimum.at(parent, corners[:, k], low)
        parent = parent[parent]
        if np.array_equal(parent, before):
            break
    _, label = np.unique(parent[corners[:, 0]], return_inverse=True)
    return label.reshape(-1)


def describe(positions, triangles):
    """Per triangle: its piece, and per piece: the width it shows, the centre of its bounds and box frames."""
    label = pieces(positions, triangles)
    order = np.argsort(label, kind="stable")
    starts = np.concatenate([[0], np.flatnonzero(np.diff(label[order]))+1, [len(order)]])
    width, centre, boxes = [], [], []
    normal = np.cross(positions[triangles[:, 1]]-positions[triangles[:, 0]],
                      positions[triangles[:, 2]]-positions[triangles[:, 0]])
    length = np.linalg.norm(normal, axis=1)
    normal = normal/np.maximum(length, 1e-12)[:, None]
    for a, b in zip(starts[:-1], starts[1:]):
        own = order[a:b]
        points = positions[triangles[own].reshape(-1)]
        frame = np.eye(3)
        if len(own) == 12:
            # A box: take its axes from two of its faces that stand square to each other.
            first = normal[own[0]]
            square = [n for n in normal[own] if abs(float(n @ first)) < 1e-3]
            if square:
                frame = np.stack([first, square[0], np.cross(first, square[0])])
        local = points @ frame.T
        lo, hi = local.min(0), local.max(0)
        spans = np.sort(hi-lo)
        wide = float(spans[1])
        if spans[0] > 1e-4:
            # A solid's thickness as the eye meets it: its skin over its length. A long bent rail
            # has a large box but only a rail's width.
            wide = min(wide, float(length[own].sum()/2/(np.pi*max(spans[2], 1e-9))))
        if np.all(np.abs(normal[own, 1]) > .9):
            wide = 1e3  # paint and paving lie flat on the ground: thin, but their loss is plain to see
        width.append(wide)
        centre.append((points.min(0)+points.max(0))/2)
        closed_box = len(own) == 12 and len(np.unique(np.round(points*20000).astype(np.int64), axis=0)) == 8
        if closed_box and np.all(hi-lo > .004):
            boxes.append((len(width)-1, frame, lo, hi, points.min(0), points.max(0)))
    return label, np.array(width), np.array(centre), boxes


def buried(positions, triangles, label, boxes, opaque):
    """Which triangles lie wholly within another piece's solid box. `opaque` marks triangles whose box may hide."""
    corner = positions[triangles]
    face = np.cross(corner[:, 1]-corner[:, 0], corner[:, 2]-corner[:, 0])
    face /= np.maximum(np.linalg.norm(face, axis=1), 1e-12)[:, None]
    # Step a little off each corner along the face, and toward the middle, so shared planes do not count.
    probe = corner+(corner.mean(1, keepdims=True)-corner)*.02+face[:, None, :]*.002
    hidden = np.zeros(len(triangles), bool)
    low, high = probe.min(1), probe.max(1)
    solid_piece = np.zeros(label.max()+1, bool)
    solid_piece[np.unique(label[opaque])] = True
    for piece, frame, lo, hi, amin, amax in boxes:
        if not solid_piece[piece]:
            continue
        near = np.flatnonzero(~hidden & (label != piece) & np.all(low >= amin-1e-4, axis=1)
                              & np.all(high <= amax+1e-4, axis=1))
        if len(near):
            local = probe[near] @ frame.T
            hidden[near[np.all((local > lo+1e-4) & (local < hi-1e-4), axis=(1, 2))]] = True
    return hidden


def keep(kind, width, near):
    """Which pieces of one material survive, `near` being each piece's closest viewing distance."""
    if kind in CARDS:
        return np.ones(len(width), bool)
    return width >= near*(LEAF_WIDTH if kind in LEAVES else SOLID_WIDTH)


# Widths, in metres, of the coarser sets the player draws from a distance, widest first (see batch.ts).
COARSE = (.2, .056, .018)
MASSED = 4


def classes(kind, width):
    """Per piece: 0 drawn from any distance, up to 3 drawn only close by."""
    if kind in CARDS:
        return np.zeros(len(width), int)
    # A single bract or leaf is tiny, but a spray of them is not: losing them all at once shows.
    seen = width*(MASSED if kind in LEAVES else 1)
    return sum((seen < limit).astype(int) for limit in COARSE)
