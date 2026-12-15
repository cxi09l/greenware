"""CPU-only geometry checks. No Greenware build, renderer, external process or output."""
import sys
from pathlib import Path


def guard(event, args):
    if event == "import" and args[0].split(".")[0] in {"greenware", "wgpu", "moderngl", "bpy", "playwright"}:
        raise RuntimeError(f"Geometry audit cannot draw through {args[0]}")
    if event in {"subprocess.Popen", "os.system", "socket.connect"}:
        raise RuntimeError("Geometry audit cannot run outside Python")


sys.addaudithook(guard)

import runpy
import numpy as np


def audit(name):
    functions = runpy.run_path(str(Path(__file__).with_name(name+".gw.py")))
    scene = functions["instrument" if name == "armillary" else "geometry"]()
    ntri = 0
    low = np.array([np.inf]*3)
    high = -low
    faults = []
    for role, p, f, n, uv, colour in scene.groups():
        assert len(n) == len(uv) == len(colour) == len(p)
        assert colour.min() >= 0 and colour.max() <= 1
        assert np.max(abs(np.linalg.norm(n, axis=1)-1)) < .001
        p = p.astype("f4").astype(float)
        low = np.minimum(low, np.min(p, axis=0))
        high = np.maximum(high, np.max(p, axis=0))
        a, b, c = p[f].transpose(1, 0, 2)
        tn = np.cross(b-a, c-a)
        mag = np.linalg.norm(tn, axis=1)
        vote = (tn[:, None, :]*n[f]).sum(axis=2)/np.maximum(mag[:, None], 1e-14)
        q, r, t = uv[f].astype("f4").astype(float).transpose(1, 0, 2)
        du, dv = r-q, t-q
        area = du[:, 0]*dv[:, 1] - du[:, 1]*dv[:, 0]
        ntri += len(f)
        for field, broken in {
            "area": mag < 1e-10, "back": np.min(vote, axis=1) <= 0,
            "texture": np.abs(area)<1.e-13,
        }.items():
            if broken.any():
                i = np.flatnonzero(broken)[0]
                faults.append((role, field, int(broken.sum()), i,
                               np.round(a[i], 4).tolist(), np.round(vote[i], 2).tolist()))
    print(name, ntri, "triangles,", len(scene.parts), "finishes,", low.round(3), high.round(3))
    for fault in faults:
        print("  ", *fault)
    return not faults


if __name__ == "__main__":
    from survey import structures
    from navigation import check, walk
    names = sys.argv[1:] or sorted({name for name, *_ in structures()})
    check(walk())
    sys.exit(int(not all([audit(name) for name in names])))
