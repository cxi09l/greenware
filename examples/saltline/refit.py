"""Changes of fit for Afterglow that her body and her clothes share.

settle() takes depth off the chest. The body and every garment go through the same
function, so the layers keep their order. zip_up() draws the jacket's two front panels
round the body until the zip meets, and leaves the collar open.

Millimetres, +Z up, front -Y. Vary CHEST and ZIP_TOP to change the fit.
"""
import numpy as np
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import cKDTree

CHEST = .42            # share of the chest's depth taken off, 0 for none
ZIP_TOP = 1392.        # the zip is closed up to here
OPEN = 58.             # and lets the collar fall open over this height
SIDE = 235.            # the panels are drawn across from this far out
MARGIN = 11.           # clear distance between the jacket and the layer under it
TEETH = '#cdaeb9'
SHELL = ('#c92466', .43, .04, '#000000', 1, True)
FACING = ('#65102d', .67, .04, '#000000', 1, True)


def _ease(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def settle(q):
    x, y, z = np.asarray(q, float).T
    share = CHEST * np.exp(-((z - 1250) / 80) ** 2) * _ease((225 - np.abs(x)) / 85)
    back = -62.
    return np.stack([x, np.where(y < back, back + (y - back) * (1 - share), y), z], -1)


def carry(change, q, normals, step=.5):
    """Move points by `change` and turn their normals with the surface."""
    moved = change(q)
    if normals is None:
        return moved, None
    slopes = np.stack([(change(q + step * axis) - change(q - step * axis)) / (2 * step) for axis in np.eye(3)], -1)
    turned = np.linalg.solve(slopes.transpose(0, 2, 1), normals[:, :, None])[:, :, 0]
    return moved, turned / np.maximum(np.linalg.norm(turned, axis=1), 1e-9)[:, None]


def _closing(front):
    """The change that closes the front, from the points of the open jacket's front."""
    levels = np.arange(1150., 1521., 8.)
    edge = np.array([np.abs(front[np.abs(front[:, 2] - z) < 9][:, 0]).max(initial=0) and
                     np.quantile(np.sort(np.abs(front[np.abs(front[:, 2] - z) < 9][:, 0]))[:12], .5) for z in levels])
    edge[edge == 0] = 1e3
    seen = edge < 300
    edge = np.interp(levels, levels[seen], edge[seen])

    def change(q):
        # The shift depends on the place across the front and fades toward the sides, so a
        # sleeve and the armhole edge behind it move together and stay overlapped.
        x, y, z = q.T
        across = np.abs(x)
        at = np.interp(z, levels, edge) - .5
        shift = at * np.clip((SIDE - across) / (SIDE - at), 0, 1)
        shift *= (1 - _ease((z - ZIP_TOP) / OPEN)) * _ease((-y - 15) / 60)
        out = q.copy()
        out[:, 0] = np.where(x < 0, -1., 1.) * np.maximum(across - shift, 0)
        return out
    return change


def _clearing(cloth, under):
    """The change that holds the closed front clear of the layer under it.

    Every piece moves by one field over the front, so linings stay behind their shells.
    """
    ahead = under[(under[:, 1] < -5) & (under[:, 2] > 1140) & (np.abs(under[:, 0]) < 190)]
    cell = np.round(ahead[:, [0, 2]] / 7)
    keys, at = np.unique(cell, axis=0, return_inverse=True)
    depth = np.full(len(keys), np.inf)
    np.minimum.at(depth, at.ravel(), ahead[:, 1])
    surface = LinearNDInterpolator(keys * 7, depth)
    cloth = cloth[cloth[:, 1] < -5]
    need = np.nan_to_num(cloth[:, 1] - (surface(cloth[:, [0, 2]]) - MARGIN), nan=0.)
    short = need > 0
    if not short.any():
        return lambda q: q
    places, need = cloth[short][:, [0, 2]], need[short]
    tree = cKDTree(places)

    def change(q):
        reach, near = tree.query(q[:, [0, 2]], k=min(24, len(places)), distance_upper_bound=60)
        fade = _ease(1 - reach / 60)
        push = np.where(np.isfinite(reach), np.r_[need, 0.][near] * fade, 0.).max(axis=1)
        out = q.copy()
        out[:, 1] -= push * _ease((-q[:, 1] - 5) / 45)
        return out
    return change


def _placket(pieces):
    """A strip of facing behind the zip, so nothing shows between the teeth."""
    teeth = np.concatenate([p[2] for p in pieces if p[0] == 'jacket' and p[1][0] == TEETH]) * 1000
    teeth = teeth[(np.abs(teeth[:, 0]) < 9) & (teeth[:, 1] < -20) & (teeth[:, 2] > 1180)]
    heights = np.arange(1184., ZIP_TOP + 14, 9.)
    depth = np.array([np.median(teeth[np.argsort(np.abs(teeth[:, 2] - z))[:40], 1]) for z in heights])
    depth = np.convolve(np.pad(depth, 2, 'edge'), np.ones(5) / 5, 'valid')
    across = np.array([-13., 0., 13.])
    q = np.stack([np.tile(across, len(heights)), np.repeat(depth, 3) + 3.5, np.repeat(heights, 3)], -1)
    grid = np.arange(len(q)).reshape(-1, 3)
    a, b, c, d = grid[:-1, :-1].ravel(), grid[:-1, 1:].ravel(), grid[1:, 1:].ravel(), grid[1:, :-1].ravel()
    faces = np.concatenate([np.stack([a, b, c], -1), np.stack([a, c, d], -1)])
    return ['jacket', FACING, q * .001, faces, None, None, q * .001]


def _side_panels(pieces):
    """The jacket's side panels: they follow the layer beneath from the front, under the sleeve."""
    under = max((p for p in pieces if p[0] == 'base_layer'), key=lambda p: len(p[2]))
    q, faces, normals = under[2] * 1000, under[3], under[4]
    if normals is None:
        normals = np.zeros_like(q)
        a, b, c = q[faces].transpose(1, 0, 2)
        for corner in range(3):
            np.add.at(normals, faces[:, corner], np.cross(b - a, c - a))
        normals /= np.maximum(np.linalg.norm(normals, axis=1), 1e-9)[:, None]
    x, y, z = np.abs(q[:, 0]), q[:, 1], q[:, 2]
    inside = (x > 92) & (x < 205) & (z > 1192) & (z < 1352) & (y < 70)
    faces = faces[inside[faces].all(axis=1)]
    used, faces = np.unique(faces, return_inverse=True)
    q = (q[used] + normals[used] * (MARGIN - 3.)) * .001
    return ['jacket', SHELL, q, faces.reshape(-1, 3), normals[used], None, q]


def refit(pieces):
    """Take the recorded pieces (metres) to the smaller chest and the closed jacket, in place."""
    for piece in pieces:
        moved, piece[4] = carry(settle, piece[2] * 1000, piece[4])
        piece[2] = moved * .001
    jacket = [p for p in pieces if p[0] == 'jacket']
    front = np.concatenate([p[2] for p in jacket]) * 1000
    changes = [_closing(front[front[:, 1] < -20])]
    # Whole triangles have to clear, not only their corners.
    corners = np.concatenate([p[2][p[3]] for p in jacket]) * 1000
    shares = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1], [.5, .5, 0], [0, .5, .5], [.5, 0, .5], [1 / 3] * 3])
    closed = np.einsum('sk,nkd->nsd', shares, changes[0](corners.reshape(-1, 3)).reshape(corners.shape)).reshape(-1, 3)
    under = np.concatenate([p[2] for p in pieces if p[0] == 'base_layer']) * 1000
    changes.append(_clearing(closed, under))
    for piece in pieces:
        if piece[0] in ('jacket', 'sleeves'):
            for change in changes:
                moved, piece[4] = carry(change, piece[2] * 1000, piece[4])
                piece[2] = moved * .001
        piece[6] = piece[2]
    pieces += [_placket(pieces), _side_panels(pieces)]
