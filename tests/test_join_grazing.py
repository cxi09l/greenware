"""Full author-frame phase regression for grazing equal-radius tube joins."""
import hashlib
from pathlib import Path
import runpy
from types import SimpleNamespace

import numpy as np
import pytest

from greenware.draw import join_repair
from greenware.draw.kinds import _against_normals, draw_shape, faces_with_their_normals
from greenware.draw.merge import draw_level
from greenware.draw.solids import boolean, to_manifold
from greenware.errors import Fault
from greenware.record.binary import BinaryReader
from greenware.record.schema import PartsRecord
from helpers.three_ways import cli, mcp, sdk, three_ways
from test_profile_solids import closed

FIXTURE = Path(__file__).parent / "fixtures" / "grazing_frame.gw.py"
PHASES = (0, 0.1, 1.40625, 2.8125, 4.21875, 5.625, 7.03125, 8.4375, 9.84375, 11.25)


def frame(phase):
    source = runpy.run_path(str(FIXTURE))
    params = {**source["PARAMS"], "phase_deg": phase}
    a = source["build"](SimpleNamespace(**params))
    rec = PartsRecord.model_validate(a.to_record(source="0" * 64, params=params))
    return rec, BinaryReader(a.binary_bytes())


@pytest.mark.parametrize("phase", PHASES)
def test_complete_authors_frame_joins_across_facet_phases(phase):
    rec, binary = frame(phase)
    (primitive,) = draw_level(rec, binary=binary).primitives
    mesh = primitive.mesh
    assert closed(mesh)
    assert not len(_against_normals(mesh.positions, mesh.normals, mesh.indices))
    assert len(to_manifold(mesh).decompose()) == 1
    if phase == 5.625:
        assert mesh.triangles == 10212


def test_successful_half_facet_join_keeps_original_geometry_and_vertex_arrays(monkeypatch):
    rec, binary = frame(5.625)
    shape = rec.parts[0].shape.model_dump()
    original = draw_shape(shape, binary=binary)
    monkeypatch.setattr(join_repair, "retry_join", lambda result, operands, meshes: result.to_mesh())
    baseline = draw_shape(shape, binary=binary)
    for name in ("positions", "normals", "uv0", "indices"):
        np.testing.assert_array_equal(getattr(original, name), getattr(baseline, name))


def test_join_retry_preserves_a_separate_thin_coloured_component(monkeypatch):
    rec, binary = frame(0)
    shape = rec.parts[0].shape.model_dump()
    first, second = [draw_shape(s, binary=binary) for s in shape["operands"]]
    thin = draw_shape({"kind": "box", "params": {"size": [3e-6, 0.015, 0.02]}, "at": [0.7, 0.1, 0.3]})
    thin.colors = np.column_stack([
        np.tile([0.1, 0.3, 0.65, 0.85], 6), np.full(24, 0.22), np.full(24, 0.78), np.ones(24),
    ]).astype(np.float32)
    thin.values["marker"] = np.linspace(0.2, 0.9, 24)
    candidate = boolean("join", first, [second, thin])
    with monkeypatch.context() as patch:
        patch.setattr(join_repair, "retry_join", lambda result, operands, meshes: result.to_mesh())
        baseline = boolean("join", first, [second, thin])
    assert len(_against_normals(baseline.positions, baseline.normals, baseline.indices)) == 1
    assert not len(_against_normals(candidate.positions, candidate.normals, candidate.indices))
    assert closed(candidate) and len(to_manifold(candidate, ("marker",), True).decompose()) == 2

    def marker_surface(mesh):
        ids = mesh.indices[np.all(mesh.positions[mesh.indices, 0] > 0.6, axis=1)]
        attrs = np.column_stack([mesh.positions, mesh.normals, mesh.uv0, mesh.colors, mesh.values["marker"]])
        return np.unique(join_repair._sorted_corners(attrs[ids]), axis=0)

    np.testing.assert_array_equal(marker_surface(candidate), marker_surface(baseline))
    assert marker_surface(candidate).shape[0] == 12


def test_a_protected_source_seam_keeps_its_refusal_and_half_facet_step():
    rec, binary = frame(0)
    shape = rec.parts[0].shape.model_dump()
    first, second = [draw_shape(s, binary=binary) for s in shape["operands"]]
    first.values["marker"] = np.linspace(0.2, 0.9, len(first.positions))
    result = boolean("join", first, [second])
    assert "marker" in result.values
    with pytest.raises(Fault, match="near-coplanar seam") as e:
        faces_with_their_normals(result.positions, result.normals, result.indices, shape)
    assert "own X axis by half a facet (5.625 degrees)" in e.value.next


def test_zero_phase_complete_frame_emits_the_same_bytes_three_ways(workspace):
    path = Path("programs/grazing_frame.gw.py")
    path.write_bytes(FIXTURE.read_bytes())
    digests = []
    for route in (sdk, cli, mcp):
        built = route("build", program=path.as_posix(), params={"phase_deg": 0.0}, out=route.__name__)
        assert built.get("asset") == "grazing_frame", built
        folder = Path(built["bundle"])
        digests.append(tuple(hashlib.sha256((folder / name).read_bytes()).hexdigest()
                             for name in ("grazing_frame.glb", "grazing_frame.parts.bin")))
    assert len(set(digests)) == 1
    assert three_ways("check", bundle=built["bundle"])["ok"]