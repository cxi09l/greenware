"""Optional at-rest surface contacts. Each emitted part is one vertex in the graph."""
from __future__ import annotations

from collections import defaultdict
import numpy as np

from greenware.measure.surface import point_faces, segment_faces, surface_gap

# Ten micrometres absorbs small roundoff at a shared face. Report it with every answer.
TOLERANCE = .00001


def _touching(a, b):
    """The same distance test as surface_gap, stopping at contact instead of finding the nearest gap."""
    if a.solid is not None and b.solid is not None:
        return surface_gap(a, b) <= TOLERANCE
    # Foliage has many small, open surfaces. Only face boxes within the
    # tolerance can meet. Bound both the box comparisons and the expanded
    # vertex/edge tests, even for meshes with many overlapping faces.
    left, right = sorted((a.faces, b.faces), key=len)
    low, high = right.min(axis=1), right.max(axis=1)
    for start in range(0, len(left), 64):
        block = left[start:start + 64]
        lo = block.min(axis=1)[:, None]
        hi = block.max(axis=1)[:, None]
        count = 16384 // len(block)
        for offset in range(0, len(right), count):
            bounds = slice(offset, offset + count)
            # Compute the gap first, just as the distance test does. Expanding a
            # box across zero instead can reject a separation rounded to the limit.
            i, j = np.nonzero((np.maximum(lo - high[bounds], low[bounds] - hi) <= TOLERANCE).all(axis=2))
            for first in range(0, len(i), 512):
                pairs = slice(first, first + 512)
                x, y = block[i[pairs]], right[offset + j[pairs]]
                # Both directions matter. A vertex can land inside a face,
                # or two edges can cross with every vertex outside.
                for faces, opposite in ((x, y), (y, x)):
                    target = np.repeat(opposite, 3, axis=0)
                    points = faces.reshape(-1, 3)
                    if np.sqrt(point_faces(points[:, None], target).min()) <= TOLERANCE:
                        return True
                    ends = np.roll(faces, -1, axis=1).reshape(-1, 3)
                    if np.sqrt(segment_faces(points, ends, target).min()) <= TOLERANCE:
                        return True
    return False


def connected(surfaces):
    """Find components without constructing an all-pairs distance matrix."""
    if not surfaces:
        return []
    ids = sorted(surfaces)
    lo = np.array([surfaces[i].faces.min(axis=(0, 1)) for i in ids])
    hi = np.array([surfaces[i].faces.max(axis=(0, 1)) for i in ids])
    # Sweep in the direction with most separation relative to part width.
    axis = int(np.argmax(np.ptp(lo, axis=0) / np.maximum((hi-lo).mean(axis=0), TOLERANCE)))
    order = np.argsort(lo[:, axis], kind="stable").tolist()
    parent = list(range(len(ids)))
    size = [1]*len(ids)

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    active = []
    for i in order:
        active = [j for j in active if lo[i, axis] - hi[j, axis] <= TOLERANCE]
        if active:
            candidates = np.maximum(lo[active] - hi[i], lo[i] - hi[active]) <= TOLERANCE
            for col in np.flatnonzero(candidates.all(axis=1)):
                j = active[col]
                a, b = root(i), root(j)
                if a == b:
                    continue
                if _touching(surfaces[ids[i]], surfaces[ids[j]]):
                    if size[a] < size[b]:
                        a, b = b, a
                    parent[b] = a
                    size[a] += size[b]
        active.append(i)
    groups = defaultdict(list)
    for i, pid in enumerate(ids):
        groups[root(i)].append(pid)
    return sorted(groups.values(), key=lambda row: (-len(row), row[0]))


def contact_report(identity, parts, level, groups, detail):
    from greenware.ops.measure import MeasureResult

    from greenware.measure.report import REPORT_CHARS

    total = sum(map(len, groups))

    def answer(sets, width):
        rows = []
        partial = sets < len(groups)
        for ids in groups[:sets]:
            kept = ids[:width]
            row = dict(count=len(ids), members=[{"id": i, "group": parts[i].group} for i in kept])
            if len(kept) < len(ids):
                row["members_not_shown"] = len(ids)-len(kept)
                partial = True
            rows.append(row)
        graph = dict(level=level, tolerance_m=TOLERANCE, parts=total,
                     component_count=len(groups), components=rows)
        if sets < len(groups):
            graph["components_not_shown"] = len(groups)-sets
        result = MeasureResult(**identity, contacts=graph)
        if partial:
            result.rest = f"Use --contacts --level {level} --detail full for every set and part."
        return result

    if detail == "full":
        return answer(len(groups), total).sized()
    # First keep the whole report whenever it fits. A member always costs more
    # than 16 JSON characters, so large scenes need no full intermediate copy.
    if total <= REPORT_CHARS // 16:
        whole = answer(len(groups), total)
        if len(whole.model_dump_json()) <= REPORT_CHARS:
            return whole

    # Show one example for as many sets as fit before listing more members.
    # A large chassis should never crowd a small, floating assembly off the page.
    def fits(high, sample):
        low = 1
        while low < high:
            n = (low+high+1)//2
            if len(sample(n).model_dump_json()) <= REPORT_CHARS:
                low = n
            else:
                high = n-1
        return low

    limit = REPORT_CHARS // 16
    count = fits(min(limit, len(groups)), lambda n: answer(n, 1))
    width = fits(min(limit, len(groups[0])), lambda n: answer(count, n))
    return answer(count, width)
