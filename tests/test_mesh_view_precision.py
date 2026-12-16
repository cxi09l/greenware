import json
import pytest

from greenware.errors import GreenwareError
from greenware.ops.mesh_view import mesh_view


def test_input_precision_matches_the_drawn_mesh(tmp_path):
    path = tmp_path / "mesh.json"
    data = {"positions": [[1,0,0],[1.00000001,0,0],[1,1,0]], "indices": [[0,1,2]]}
    path.write_text(json.dumps(data))
    assert mesh_view(str(path)).findings == [{"kind": "zero-area", "rows": [0], "count": 1}]
    path.write_text(json.dumps({"positions": [[0,0,0],[1,1,1]], "indices": [[0,1,0]]}))
    with pytest.raises(GreenwareError, match="three positions"):
        mesh_view(str(path))
