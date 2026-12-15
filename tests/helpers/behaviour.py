"""An independent reading of the sloping strips. XYZW in five float4s per sample.

P: rest position in the Z-up author frame, phase in turns from the mesh.
D: travel to the next level in the same frame, moving-family membership.
C: family anchor height, reference height, turns, fraction of travel.
A: linear root multiplier, ramp start. B: linear tip multiplier, ramp height.
"""
import math
from pathlib import Path
import shutil

import numpy as np

from greenware.bundle.read import read_bundle
from greenware.bundle.frame import from_gltf
from helpers.three_ways import sdk


def signal():
    src = Path(__file__).resolve().parents[1] / "fixtures/signal.gw.py"
    program = shutil.copyfile(src, "programs/signal.gw.py")
    made = sdk("build", program=program, params={"ramp": True})
    assert "error" not in made, made
    return read_bundle(made["bundle"])


def probes(bundle):
    fields = bundle.sidecar["values"]
    assert len(fields) == 8
    readings = {}
    for prim in bundle.levels[0][1]:
        def field(name):
            f = fields[name]
            return prim.uv_sets[f["set"]][:, "xy".index(f["channel"])]
        slide = np.column_stack([field("slide." + c) for c in "xyz"])
        for i, pos in enumerate(from_gltf(prim.positions)):
            k = int(field("part")[i])
            if k:
                u, v = prim.uv0[i]
                readings[(k, float(v), float(u))] = [*pos, field("phase")[i], *slide[i], 1.]
    assert set(k for k, _, _ in readings) == {1, 2, 3}
    assert all(0 in [t for k, t, _ in readings if k == key] for key in (1, 2, 3))
    rows = []
    for turns, blend in ((0., 0.), (.25, 0.), (.50, .5), (.75, 1.), (.25, 1.)):
        for _, vertex in sorted(readings.items()):
            rows.append([*vertex, .12, 1.9, turns, blend, .04, .2, .9, .12, 1., .78, .075, 1.45])
    # Analytic controls: fixed root, tip at exact quarter beat, static support,
    # reversed beat, out-of-range slide, and saturation at both ends of the ramp.
    for z, phase, wiggle, blend in ((.12, .25, 1., 0.), (2.02, .25, 1., 0.), (2.02, .25, 0., 0.),
                                   (2.02, .75, 1., 0.), (-.4, 0., 0., -.5), (2., 0., 0., 1.25)):
        rows.append([0., 0., z, phase, -.23, .32, .4, wiggle, .12, 1.9, 0., blend, .04, .2, .9, .12, 1., .78, .075, 1.45])
    return np.array(rows, dtype=np.float32), sorted(readings)


def predict(rows):
    out = []
    for row in rows.astype(float):
        p, d, c, a, b = row.reshape(5, 4)
        fraction = min(1., max(0., c[3]))
        x, y, z = d[:3] * fraction
        rise = p[2] + z - c[0]
        strength = d[3] * rise**2 / c[1] * math.sin(math.tau * (p[3] + c[2] - x/4))
        f = max(0., min(1., (p[2] + z - a[3]) / b[3]))
        out.append([x + .085 * strength, y - .025 * strength, z, *(a[:3] + (b[:3] - a[:3]) * f)])
    return np.array(out)


def verify(rows, got, keys, tolerance):
    result = np.asarray(got, dtype=float)
    expected = predict(rows)
    assert expected.shape == result.shape and np.isfinite(result).all()
    residual = np.abs(expected - result)
    i, j = np.unravel_index(residual.argmax(), residual.shape)
    assert residual.max() < tolerance, (i, j, result[i], expected[i], residual[i])
    assert np.allclose(result[-6, :3], 0, atol=tolerance)
    assert result[-5, 0] > .16 and result[-5, 1] < -.045 and result[-3, 0] < -.16
    assert np.allclose(result[-4, :3], 0, atol=tolerance)
    # A strip that disappears must remain collapsed under wind after sliding.
    gaps = []
    for frame in (3, 4):
        k = frame * len(keys)
        for height in sorted(set(t for part, t, _ in keys if part == 2)):
            at = [i+k for i, (part, t, _) in enumerate(keys) if part == 2 and t == height]
            assert len(at) == 2
            edge = rows[at, :3] + result[at, :3]
            gaps.append(float(np.linalg.norm(edge[1] - edge[0])))
    assert max(gaps) < tolerance * 4
    return {"samples": len(result), "tolerance": tolerance, "worst_m": float(residual[:, :3].max()),
            "worst_rgb": float(residual[:, 3:].max()), "closed_edge_m": max(gaps),
            "tip_motion_m": result[-5, :3].tolist(), "vectors": result.tolist()}


def wrong(rows):
    # Send one deliberately changed beat through the same native shader.
    control = rows[[-5]].copy()
    control[0, 3] = .75
    return np.vstack([rows, control])


def checked(rows, got, keys, tolerance):
    result = verify(rows, got[:-1], keys, tolerance)
    miss = abs(got[-1][0] - predict(rows[[-5]])[0, 0])
    assert miss > .30 and abs(got[-1][0] - got[-4][0]) < tolerance
    result["wrong_beat_error_m"] = float(miss)
    return result
