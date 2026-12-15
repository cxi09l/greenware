"""Match engine vertices to the same bundle vertex throughout a sampled skin animation."""
from itertools import product

import numpy as np


def match_trajectories(
    rest: np.ndarray,
    reference_rest: np.ndarray,
    pose_pairs: list[tuple[np.ndarray, np.ndarray]],
    rest_tolerance: float,
    pose_tolerance: float,
    *,
    groups: tuple[np.ndarray, np.ndarray] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return the best reference index for each engine vertex, and masks of the reference vertices
    reached at rest and over the entire clip. Engines may split or weld equivalent vertices.
    Each pair of pose arrays uses the same vertex order as its respective rest array.
    """
    cells = {}
    for i, cell in enumerate(np.floor(reference_rest / rest_tolerance).astype(np.int64)):
        cells.setdefault(tuple(cell), []).append(i)

    offsets = tuple(product((-1, 0, 1), repeat=3))
    best = np.full(len(rest), -1, dtype=np.int64)
    at_rest = np.zeros(len(reference_rest), dtype=bool)
    covered = np.zeros(len(reference_rest), dtype=bool)
    for i, (x, y, z) in enumerate(np.floor(rest / rest_tolerance).astype(np.int64)):
        nearby = [j for dx, dy, dz in offsets for j in cells.get((x + dx, y + dy, z + dz), ())]
        if groups is not None:
            # Two interchangeable garments can have identical geometry, weights and even material.
            # Treat an engine's own mesh boundaries as part of the correspondence.
            nearby = [j for j in nearby if groups[0][i] == groups[1][j]]
        if not nearby:
            continue
        delta = reference_rest[nearby] - rest[i]
        distance = np.einsum("ij,ij->i", delta, delta)
        inside = distance <= rest_tolerance ** 2
        indices = np.asarray(nearby)[inside]
        if not len(indices):
            continue

        # Evaluate each candidate over the whole clip. Switching partners between frames can
        # hide an incorrect bend just as picking one by rest position can invent one.
        at_rest[indices] = True
        peak = np.zeros(len(indices))
        for observed, expected in pose_pairs:
            delta = expected[indices] - observed[i]
            np.maximum(peak, np.einsum("ij,ij->i", delta, delta), out=peak)
        best[i] = indices[np.lexsort((distance[inside], peak))[0]]
        covered[indices[peak <= pose_tolerance ** 2]] = True
    return best, at_rest, covered
