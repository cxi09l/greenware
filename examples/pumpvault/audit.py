"""Check the floor plan and raw surfaces without building or drawing a scene."""
import sys
from pathlib import Path


def guard(event, args):
    if event == "import" and args[0].split(".")[0] in {
        "greenware", "wgpu", "moderngl", "bpy", "playwright", "OpenGL", "vulkan"
    }:
        raise RuntimeError("Geometry checks cannot draw")
    if event in {"subprocess.Popen", "os.system", "socket.connect", "os.startfile"}:
        raise RuntimeError("Geometry checks cannot start other programs")


sys.addaudithook(guard)

import runpy

import numpy as np

from navigation import check, walk
from survey import structures


def audit(name):
    functions = runpy.run_path(str(Path(__file__).with_name(name+".gw.py")))
    object_ = functions["geometry"]()
    all_triangles = []
    count = 0
    faults = []
    low = np.full(3, np.inf)
    high = -low
    for role, rows in object_.parts.items():
        for key, (p, f, n, uv, c) in rows.items():
            assert p.shape[1] == 3 and p.shape == n.shape == c.shape and uv.shape == (len(p), 2)
            assert np.isfinite(uv).all() and np.isfinite(p).all() and np.isfinite(n).all()
            assert 0 <= c.min() <= c.max() <= 1
            assert np.max(abs(np.linalg.norm(n, axis=1)-1)) < .0001
            p, uv = p.astype("f4").astype(float), uv.astype("f4").astype(float)
            low = np.minimum(low, p.min(axis=0))
            high = np.maximum(high, p.max(axis=0))
            a, b, h = p[f].transpose(1, 0, 2)
            normal = np.cross(b-a, h-a)
            mag = np.linalg.norm(normal, axis=1)
            votes = (normal[:, None, :]*n[f]).sum(axis=2)/np.maximum(mag[:, None], 1.e-14)
            a0, b0, c0 = uv[f].transpose(1, 0, 2)
            u, v = b0-a0, c0-a0
            area = u[:, 0]*v[:, 1]-u[:, 1]*v[:, 0]
            for label, mask in {
                "degenerate": mag < 1.e-10, "reverse": votes.min(axis=1) <= 0,
                "collapsed UV": np.abs(area) < 1.e-13,
            }.items():
                if mask.any():
                    i = np.flatnonzero(mask)[0]
                    faults.append((name, key, label, int(mask.sum()), a[i].round(5).tolist()))
            count += len(f)
            all_triangles.append(p[f])
    for fault in faults[:12]:
        print("  ", *fault)
    print(name, count, "triangles,", len(object_.parts), "finishes,", low.round(3), high.round(3))
    assert count and not faults
    return (count, len(object_.parts)), np.concatenate(all_triangles)


def reaches_box(triangles, low, high):
    """Separating axes for triangles whose bounding boxes overlap the corridor."""
    if not len(triangles):
        return False
    low, high = np.asarray(low), np.asarray(high)
    candidates = (triangles.max(axis=1)>=low).all(axis=1) & (triangles.min(axis=1)<=high).all(axis=1)
    if not candidates.any():
        return False
    q = triangles[candidates]-.5*(low+high)
    extent = .5*(high-low)
    a = q[:, 1]-q[:, 0]
    b = q[:, 2]-q[:, 1]
    axes = [np.cross(a, b)]
    for side in (a, b, a+b):
        axes.extend(np.cross(side, axis) for axis in np.eye(3))
    separated = np.zeros(len(q), dtype=bool)
    for axis in axes:
        radius = abs(axis)@extent
        length = np.einsum("ijk,ik->ij", q, axis)
        separated |= (length.min(axis=1)>radius) | (length.max(axis=1)<-radius)
    return not separated.all()


def camera_checks(stock, layout):
    """Test the exported empty boxes in the physical position of every module."""
    data = walk()
    conflicts = []
    for name, key, at, yaw in layout:
        assert yaw in (0, 180)
        sign = np.array((1, 1, 1)) if yaw==0 else np.array((-1, -1, 1))
        triangles = stock[name]*sign + at
        for i, (lo, hi) in enumerate(data["corridors"]):
            if reaches_box(triangles, lo, hi):
                conflicts.append((key, i))
    print("Camera corridors", len(data["corridors"]), "conflicts", conflicts)
    assert not conflicts


def main(names):
    check(walk())
    stock, triangles = {}, {}
    layout = list(structures())
    assert len(layout) == len(set(key for _, key, *_ in layout))
    for name in names or sorted(set(row[0] for row in layout)):
        stock[name], triangles[name] = audit(name)
    if not names:
        camera_checks(triangles, layout)
        counts = [stock[name] for name, *_ in layout]
        print("Unique", np.sum(list(stock.values()), axis=0))
        print("Placed", np.sum(counts, axis=0), len(layout), "instances")


if __name__ == "__main__":
    main(sys.argv[1:])
