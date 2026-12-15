"""Program, record, file, motion and placement agreement for an authored skeletal performance."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

from conftest import validate_glbs
from greenware import Asset, box, read
from greenware.bundle.ids import fingerprint
from greenware.bundle.read import doc_skin, parse_glb, read_bundle
from greenware.errors import GreenwareError
from greenware.motion import Skeleton
from helpers.three_ways import sdk, three_ways

PROGRAM = """from greenware import Asset, tube, box


def build(p):
    a = Asset("signal")
    post = a.bone("post", at=(0.2, -0.1, 0.3), toward=(1, 0, 0), length=0.35)
    boom = a.bone("boom", on=post, toward=(0, 1, 1), length=0.42)
    a.part(tube(0.35, radius=0.04), material="steel", group="post", on=post)
    a.part(box(0.1, 0.04, 0.42), material="orange", group="flag", on=boom)
    a.slot("banner", groups=["flag"])
    a.levels(2)
    a.clip("signal_up", times=[0., 0.5, 1.],
           rotations={post: [(0,0,0,1), (0,0,1,1), (0,0,0,-1)],
                      "boom": [(0,0,0,1), (1,0,0,1), (0,0,0,1)]},
           translations={"post": [(0,0,0), (0.1,0.12,0.07), (0,0,0)],
                         boom: [(0,0,0), (0.03,-0.02,0.05), (0,0,0)]})
    a.clip("settle", times=[0., 1.2], translations={boom: [(0,0,0), (0,0,-0.085)]})
    return a
"""

TWICE = """from greenware import Scene


def build(p):
    a = Scene("semaphore")
    s = a.asset("signal.gw.py")
    a.place(s, at=(0, 0, 0))
    a.place(s, at=(3, 1, 0), turn=90)
    return a
"""


def test_frames_delivered_through_three_routes_and_every_level(workspace):
    file = Path("programs/signal.gw.py")
    file.write_text(PROGRAM, encoding="utf-8")
    result = three_ways("build", program=file.as_posix())
    folder = workspace / result["bundle"]
    b = read_bundle(folder)
    assert len(b.levels) == 2
    assert b.skin.clip == "test"
    assert [c["name"] for c in b.sidecar["skeleton"]["clips"]] == ["signal_up", "settle"]
    for level, (doc, _) in enumerate(b.levels):
        assert [a["name"] for a in doc["animations"]] == ["test", "signal_up", "settle"]
        model = read(str(folder), level=level)
        assert list(model.clips) == ["signal_up", "settle"]
        bind = Skeleton.from_built(model)
        for t in (0., .25, .5, .75, 1.):
            fraction = 1 - abs(2 * t - 1)
            c, s = np.cos(fraction * np.pi/2), np.sin(fraction * np.pi/2)
            expected = bind.pose({"post": [[c,-s,0], [s,c,0], [0,0,1]], "boom": [[1,0,0],[0,c,-s],[0,s,c]]},
                                 {"post": fraction * np.array([.1,.12,.07]),
                                  "boom": fraction * np.array([.03,-.02,.05])})
            np.testing.assert_allclose(model.pose("signal_up", t), expected, atol=4e-7)
        np.testing.assert_allclose(model.pose("settle", 2.), bind.pose(shifts={"boom": [0.,0.,-.085]}), atol=4e-7)
        with pytest.raises(ValueError, match="clip"):
            model.pose("missing", 0)
        for bad_time in (np.nan, 1j, "0.3", True, np.bool_(True), np.inf):
            with pytest.raises(ValueError, match="finite"):
                model.pose("settle", bad_time)
    assert all(not (r["errors"] or r["warnings"]) for r in validate_glbs(sorted(folder.glob("*.glb"))))
    assert sdk("check", bundle=result["bundle"])["ok"]
    original = fingerprint([p for _, p in b.levels], b.sidecar, skin=b.skin)
    b.skin.clips[0].tracks[0].values[1] *= -1
    assert fingerprint([p for _, p in b.levels], b.sidecar, skin=b.skin) != original
    raw, data = parse_glb((folder / "signal.glb").read_bytes())
    bad = deepcopy(raw)
    bad["animations"][2]["channels"][0]["target"]["node"] = 0
    with pytest.raises(GreenwareError, match="clip"):
        doc_skin(bad, data)
    output = raw["animations"][1]["samplers"][0]["output"]
    view = raw["accessors"][output]["bufferView"]
    for table, index, key, value in [
        ("accessors", output, "count", -1),
        ("accessors", output, "bufferView", -1),
        ("accessors", output, "normalized", True),
        ("accessors", output, "byteOffset", 4),
        ("bufferViews", view, "buffer", 1),
        ("bufferViews", view, "byteLength", 16),
        ("bufferViews", view, "byteStride", 32),
        ("bufferViews", view, "byteOffset", len(data)),
        ("bufferViews", view, "byteOffset", False),
    ]:
        bad = deepcopy(raw)
        bad[table][index][key] = value
        with pytest.raises(GreenwareError, match="clip"):
            doc_skin(bad, data)
    file.write_text(PROGRAM.replace("-0.085", "-0.185"), encoding="utf-8")
    revised = sdk("build", program=file.as_posix())
    assert read_bundle(workspace / revised["bundle"]).sidecar["output_id"] != b.sidecar["output_id"]


def test_two_independently_playable_placements_share_key_buffers(workspace):
    Path("programs/signal.gw.py").write_text(PROGRAM, encoding="utf-8")
    Path("programs/semaphore.scene.gw.py").write_text(TWICE, encoding="utf-8")
    r = three_ways("build", program="programs/semaphore.scene.gw.py")
    path = workspace / r["bundle"] / "semaphore.scene.glb"
    doc, _ = parse_glb(path.read_bytes())
    clips = doc["animations"]
    assert len(clips) == len({c["name"] for c in clips}) == 4
    assert all("test" not in c["name"] for c in clips)
    for a, b in zip(clips[:2], clips[2:], strict=True):
        assert a["samplers"] == b["samplers"]
        for i, animation in enumerate((a, b)):
            nodes = {ch["target"]["node"] for ch in animation["channels"]}
            assert nodes <= set(doc["skins"][i]["joints"])
    report, = validate_glbs([path])
    assert not (report["errors"] or report["warnings"])
    assert sdk("check", bundle=r["bundle"])["ok"]


@pytest.mark.parametrize("times,r,t,match", [
    ([False,1], {}, {"root": [[0]*3]*2}, "numbers"),
    ([0,1], {}, {"root": [[0, np.bool_(True), .1], [0, 0, 0]]}, "numbers"),
    ([0,0], {}, {"root": [[0]*3]*2}, "increasing"),
    ([0.,1.,1.+1e-10], {}, {"root": [[0]*3]*3}, "increasing"),
    ([1,2], {}, {"root": [[0]*3]*2}, "zero"),
    ([0,np.inf], {}, {"root": [[0]*3]*2}, "finite"),
    ([0,1], {"root": [[0]*4]*2}, {}, "zero"),
    ([0,1], {"root": [[0,0,np.nan,1]]*2}, {}, "finite"),
    ([0,1], {"other": [[0,0,0,1]]*2}, {}, "bone"),
    ([0,1], {}, {"root": [[0]*3]}, "shape"),
    ([0,1], {}, {}, "track"),
])
def test_bad_track_is_rejected_before_any_buffer_is_written(times,r,t,match):
    a = Asset("signal")
    a.bone("root")
    with pytest.raises(ValueError, match=match):
        a.clip("twitch", times=times, rotations=r, translations=t)
    assert a.binary_bytes() == b""


def test_clip_names_owner_and_record():
    from greenware.record.schema import PartsRecord
    a = Asset("signal")
    root = a.bone("root")
    a.part(box(.1,.1,.1), group="head", material="steel", on=root)
    other = Asset("different").bone("root")
    kwargs = dict(times=[0.,1.], translations={root: np.zeros((2,3))})
    a.clip("Sweep", **kwargs)
    for name in ("sweep", "Test", "RESET", "a/b", "sweep\n"):
        with pytest.raises(ValueError, match="clip"):
            a.clip(name, **kwargs)
    with pytest.raises(ValueError, match="another asset"):
        a.clip("bad", times=[0.,1.], translations={other: np.zeros((2,3))})
    record = a.to_record(source="signal.gw.py", params={})
    PartsRecord.model_validate(record)
    record["clips"][0]["translations"] = ["missing"]
    with pytest.raises(ValueError, match="bone"):
        PartsRecord.model_validate(record)
