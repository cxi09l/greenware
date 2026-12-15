"""A fitted seam should carry the same influences through storage, drawing and reduction."""
import hashlib
from pathlib import Path
import struct

import numpy as np
import pytest

from greenware import Asset, mesh, read
from greenware.bundle.read import read_bundle
from greenware.draw.merge import draw_level
from greenware.errors import GreenwareError
from greenware.motion import deform, rotate
from greenware.record.binary import BinaryReader
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways


P = [[0, 0, 0], [.1, 0, 0], [0, 0, .1], [0, .1, 0], [.7, 0, .1]]
F = [[0, 1, 2], [0, 3, 1]]
# The last vertex is unused. Its tiny second influence still needs validation.
W = {"b": [0, .5, .7, .25, 1 / 65535], "a": [1, .5, .3, .25, 1 - 1 / 65535],
     "c": [0, 0, 0, .25, 0], "d": [0, 0, 0, .25, 0]}


def _asset(weights=W, **kw):
    a = Asset("fold")
    root = a.bone("b")
    for name in ("a", "d", "c"):
        a.bone(name, on=root)
    a.part(mesh(P, F, weights=weights, crease_deg=30, **kw), on=root, group="leaf", material="canvas")
    return a.to_record(source="0" * 64, params={}), a.binary_bytes()


def test_default_keeps_the_original_descriptor_bytes_and_draw_notes():
    record, raw = _asset()
    assert (record, raw) == _asset(weight_bits=8)
    # Recorded before the option existed. A change to the default is a file-format change.
    assert record["parts"][0]["shape"] == {"kind": "mesh", "params": {
        "positions": {"bytes": 60, "dtype": "f4", "offset": 0, "shape": [5, 3]},
        "indices": {"bytes": 24, "dtype": "u4", "offset": 60, "shape": [2, 3]},
        "crease_deg": 30., "weight_bones": ["a", "b", "c", "d"],
        "weights": {"bytes": 40, "dtype": "u4", "offset": 84, "shape": [5, 2]},
    }}
    assert hashlib.sha256(raw).hexdigest() == "35f37bac9bfc6cb59cef6bb5baa85ceeb04a622d9810f07f378967ac129d9285"
    drawn = draw_level(PartsRecord.model_validate(record), binary=BinaryReader(raw))
    assert drawn.skin_notes == {"authored_parts": [0]}


def test_four_indices_and_four_little_endian_shares_survive_a_hard_edge():
    record, raw = _asset(weight_bits=16)
    assert (record, raw) == _asset(dict(reversed(W.items())), weight_bits=np.int64(16))
    params = record["parts"][0]["shape"]["params"]
    assert params["weight_bits"] == 16
    assert params["weights"] == {"bytes": 60, "dtype": "u4", "offset": 84, "shape": [5, 3]}
    assert list(struct.iter_unpack("<4B4H", raw[84:])) == [
        (0, 0, 0, 0, 65535, 0, 0, 0),
        (0, 1, 0, 0, 32768, 32767, 0, 0),
        (1, 0, 0, 0, 45874, 19661, 0, 0),
        (0, 1, 2, 3, 16384, 16384, 16384, 16383),
        (0, 1, 0, 0, 65534, 1, 0, 0),
    ]
    drawn = draw_level(PartsRecord.model_validate(record), binary=BinaryReader(raw))
    assert drawn.skin_notes == {"authored_parts": [0], "authored_weight_bits": {"0": 16}}
    m = drawn.primitives[0].mesh
    assert len(m.positions) == 6
    source = np.linalg.norm(m.positions[:, None] - np.array(P), axis=2).argmin(axis=1)
    # Drawn joint order is b, a, d, c. Equal remainders still favor a, b, c, d.
    expected = np.array([[0, 65535, 0, 0], [32767, 32768, 0, 0],
                         [45874, 19661, 0, 0], [16384, 16384, 16383, 16384]])
    np.testing.assert_array_equal(_units(m), expected[source])
    assert not m.joints[m.weights == 0].any()


def _units(part):
    out = np.zeros((len(part.joints), 4))
    np.add.at(out, (np.arange(len(part.joints))[:, None], part.joints), np.rint(part.weights * 65535))
    np.testing.assert_array_equal(out.sum(axis=1), 65535)
    return out


@pytest.mark.parametrize("bits", [True, None, 16., 7, 32, "16", [16]])
def test_bad_precision_is_refused_at_the_call_and_on_receipt(bits):
    with pytest.raises(ValueError, match="weight_bits"):
        _asset(weight_bits=bits)
    record, _ = _asset()
    record["parts"][0]["shape"]["params"]["weight_bits"] = bits
    with pytest.raises(ValueError, match="weight_bits"):
        PartsRecord.model_validate(record)


def test_precision_alone_cannot_request_automatic_reweighting():
    with pytest.raises(ValueError, match="weights"):
        mesh(P, F, weight_bits=16)
    record, _ = _asset(weight_bits=16)
    params = record["parts"][0]["shape"]["params"]
    del params["weight_bones"], params["weights"]
    with pytest.raises(ValueError, match="weight"):
        PartsRecord.model_validate(record)


@pytest.mark.parametrize("fault", ["omitted", "wider", "narrower", "total", "repeat", "padding", "range"])
def test_precision_stride_and_unreferenced_rows_are_checked(fault):
    record, raw = _asset(weight_bits=8 if fault == "wider" else 16)
    params = record["parts"][0]["shape"]["params"]
    data = bytearray(raw)
    if fault == "omitted":
        del params["weight_bits"]
    elif fault in ("wider", "narrower"):
        params["weight_bits"] = 16 if fault == "wider" else 8
    else:
        last = params["weights"]["offset"] + 4 * 12
        if fault == "total":
            struct.pack_into("<H", data, last + 4, 65535)  # Sum is 65536, past uint16.
        elif fault == "repeat":
            data[last + 1] = data[last]
        elif fault == "padding":
            data[last + 2] = 1
        elif fault == "range":
            data[last] = 4
    failure = ValueError if fault in ("omitted", "wider", "narrower") else GreenwareError
    with pytest.raises(failure, match="weight"):
        draw_level(PartsRecord.model_validate(record), binary=BinaryReader(data))


PANELS = """import numpy as np
from greenware import Asset, mesh, simplify

def build(p):
    a = Asset("panels")
    root = a.bone("roll")
    a.bone("base", on=root)
    a.bone("trim", on=root)
    n = 13
    x, z = np.meshgrid(np.linspace(0., .125, n), np.linspace(.25, .5, n))
    xyz = np.stack([x, 0*x, z], axis=-1).reshape(-1, 3)
    j = np.arange(n*n).reshape(n, n)[:-1, :-1].reshape(-1, 1, 1)
    faces = (j + [[[0, 1, n], [n, 1, n+1]]]).reshape(-1, 3)
    t = np.repeat(np.linspace(.475, .525, n), n)
    for group, offset, weights in [
        ("left", -.125, {"base": 1.-t, "roll": t}),
        ("right", 0., {"trim": 0*t, "roll": t, "base": 1.-t}),
    ]:
        a.part(mesh(xyz + [offset, 0., 0.], faces, weights=weights, weight_bits=16,
                    uv0=xyz[:, [0, 2]]), on=root, group=group, material="cloth")
    a.levels(2, left=simplify(.55), right=simplify(.55))
    return a
"""


def test_copied_seam_keeps_its_precision_after_build_reduction_and_bend(workspace):
    Path("panels.gw.py").write_text(PANELS, encoding="utf-8")
    result = three_ways("build", program="panels.gw.py")
    assert "bundle" in result, result
    assert sdk("check", bundle=result["bundle"])["ok"]
    bundle = read_bundle(workspace / result["bundle"])
    notes = bundle.sidecar["skeleton"]["weights"]
    assert notes["authored_weight_bits"] == {"0": 16, "1": 16}
    assert notes["authored_far"] == "retained-vertex"
    assert len(bundle.levels) == 2
    pose = np.tile(np.eye(4), (3, 1, 1))
    pose[0, :3, :3] = rotate([1, 0, 0], 90)
    seam = None
    counts = []
    for level in range(2):
        asset = read(result["bundle"], level=level)
        assert len(asset.parts) == 2
        counts.append(sum(len(part.indices) for part in asset.parts))
        for part in asset.parts:
            t = _units(part)[:, 0] / 65535.
            v = part.positions
            target = .475 + (v[:, 2] - .25) * .2
            np.testing.assert_allclose(t, target, rtol=0., atol=.5005 / 65535.)
            moved = deform(v, part.joints, part.weights, pose)
            expected = v.copy()
            expected[:, 1] = -v[:, 2] * target
            expected[:, 2] = v[:, 2] * (1. - target)
            assert np.linalg.norm(moved - expected, axis=1).max() < .000006
            edge = np.flatnonzero(v[:, 0] == 0.)
            assert len(edge) == 13
            edge = edge[np.argsort(v[edge, 2])]
            pinned = np.column_stack([v[edge], t[edge], moved[edge]])
            if seam is None:
                seam = pinned
            np.testing.assert_array_equal(pinned, seam)
    assert counts[1] < counts[0]
