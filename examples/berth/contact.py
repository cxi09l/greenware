"""Bake local ambient relief into the linear vertex colours at the module scale."""
import numpy as np


def shell(points, faces, shape):
    """Sample triangle interiors in groups of similar size, in voxel coordinates."""
    cells = np.zeros(shape, bool)
    faces = points[faces]
    side = np.linalg.norm(faces-np.roll(faces, 1, axis=1), axis=2).max(axis=1)
    last = 0
    for n in (1, 2, 4, 8, 16, 32, 64, 128, 256, 512):
        sample = faces[(side>last) & (side<=n)]
        last = n
        if not len(sample):
            continue
        i,j = np.tril_indices(n+1)
        weights = np.stack((n-i,j,i-j), -1).astype('f4')/n
        size = max(1, 131072//len(weights))
        for first in range(0, len(sample), size):
            taps = (weights @ sample[first:first+size]).reshape(-1,3)
            cells[tuple(taps.astype('i4').T)] = True
    return cells


def ambient(groups):
    # Each cast uses its own cells. The same bend and edge shade therefore stay
    # with it if an author moves a cradle or places a ring on a different route.
    p = np.vstack([g[3] for g in groups]).astype('f4')
    n = np.vstack([g[5] for g in groups]).astype('f4')
    offsets = np.cumsum([0]+[len(g[3]) for g in groups[:-1]])
    f = np.vstack([g[4]+i for g,i in zip(groups, offsets, strict=True)])
    pitch = max(1., np.ptp(p,axis=0).max()/192)
    p = (p-p.min(axis=0))/pitch+13
    grid = shell(p,f,tuple((p.max(axis=0)+15).astype(int)))
    tap = p+1.25*n
    covered = np.zeros(len(n), 'f4')
    weight = np.zeros_like(covered)
    for j in range(20):
        z = (j+.5)/10.-1.
        a = j*2.399963229728653
        r = np.sqrt(1-z*z)
        direction = np.array([r*np.cos(a),r*np.sin(a),z], 'f4')
        cosine = np.sum(n*direction, axis=1)
        i = np.flatnonzero(cosine>.06)
        q = tap[i]
        visibility = np.zeros(len(i), 'f4')
        for distance, opacity in ((9,.27), (5.8,.47), (3.6,.77), (1.85,1.)):
            hit = grid[tuple((q + distance*direction).astype('i4').T)]
            visibility[hit] = opacity
        weight[i] += cosine[i]
        covered[i] += cosine[i]*visibility
    return (1.-.68*covered/np.maximum(weight,.01))[:,None]
