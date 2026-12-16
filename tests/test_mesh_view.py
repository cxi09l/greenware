"""The opt-in wireframe view works even when a normal asset build would refuse the mesh."""
import json

import pytest
from PIL import Image


@pytest.mark.parametrize("xyz,indices,kind", [
    ([[0,0,0],[1,0,0],[2,0,0]], [[0,1,2]], "zero-area"),
    ([[0,0,0],[1,0,0],[0,1,0],[0,-1,0]], [[0,1,2],[0,1,3]], "same direction"),
    ([[-1,-1,0],[1,-1,0],[0,1,0],[0,0,-1],[0,0,1],[0,2,1]], [[0,1,2],[3,4,5]], "crossing"),
])
def test_mesh_diagnostics_are_read_only(tmp_path, xyz, indices, kind):
    from greenware.ops.mesh_view import mesh_view

    src = tmp_path / "mesh.json"
    data = json.dumps({"positions": xyz, "indices": indices}).encode()
    src.write_bytes(data)
    view = tmp_path / "defect.png"
    result = mesh_view(str(src), str(view))
    assert kind in [entry["kind"] for entry in result.findings]
    assert all(0 in f["rows"] for f in result.findings)
    with Image.open(view) as img:
        assert img.width == 960 and img.height <= 480
        assert any(color == (252, 112, 87) for _, color in img.getcolors(65536))
    original = view.read_bytes()
    again = mesh_view(str(src), str(view))
    assert again.findings == result.findings and again.picture is None
    assert "exists" in again.text()
    assert src.read_bytes() == data and view.read_bytes() == original


def test_mesh_view_refuses_out_of_range_indices(tmp_path):
    from greenware.errors import GreenwareError
    from greenware.ops.mesh_view import mesh_view

    src = tmp_path / "bad.json"
    src.write_text('{"positions":[[0,0,0]],"indices":[[-1,0,0]]}')
    with pytest.raises(GreenwareError, match="indices"):
        mesh_view(str(src))
