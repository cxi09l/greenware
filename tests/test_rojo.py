"""The opt-in local Play module must be repeatable and protect edited files."""
import hashlib
from pathlib import Path

import pytest

from greenware.errors import GreenwareError
from greenware.ops.rojo import _write, module
from helpers.three_ways import cli, mcp, sdk


def test_atomic_module_reuse_and_edited_output(tmp_path):
    path = _write(tmp_path, b"return 'one'")
    assert _write(tmp_path, b"return 'one'") == path
    assert _write(tmp_path, b"return 'two'") == path
    assert path.read_bytes().endswith(b"return 'two'")
    path.write_bytes(path.read_bytes()+b" -- local edit")
    with pytest.raises(GreenwareError, match="edited"):
        _write(tmp_path, b"return 'next'")
    assert path.read_bytes().endswith(b" -- local edit")


@pytest.mark.parametrize("field", ["bones", "base_maps"])
def test_rojo_rejects_unsupported_content(field):
    with pytest.raises(GreenwareError, match="rigid"):
        module({field: [1]})


def test_rojo_public_routes_and_module_digest(workspace):
    result = sdk("build", program="programs/box.gw.py")
    assert "bundle" in result, result
    bundle = result["bundle"]
    first = sdk("roblox", bundle=bundle, rojo=True)
    assert "script" in first, first
    path = Path(first["script"])
    assert path.resolve() == (Path(bundle)/"roblox/rojo.luau").resolve()
    data = path.read_bytes()
    assert first["rojo_sha256"] == hashlib.sha256(data).hexdigest()
    assert b"CreateDataModelContentAsync" in data and b"CreateAssetAsync" not in data
    for route in (cli, mcp):
        assert route("roblox", bundle=bundle, rojo=True) == first
        assert path.read_bytes() == data
    for extra in ({"run": True}, {"editable": True}, {"level": 1}):
        assert "error" in sdk("roblox", bundle=bundle, rojo=True, **extra)


def test_byte_limit_includes_the_digest_header(tmp_path):
    name = _write(tmp_path, b"")
    body = b"a" * (195_000 - name.stat().st_size)
    assert _write(tmp_path, body).stat().st_size == 195_000
    with pytest.raises(GreenwareError, match="size limit"):
        _write(tmp_path, body+b"x")
    assert name.read_bytes().endswith(body)


def test_rojo_preserves_rigid_joints_and_sockets(workspace):
    built = sdk("build", program="programs/bracket.gw.py")
    result = sdk("roblox", bundle=built["bundle"], rojo=True)
    assert "script" in result, result
    module = Path(result["script"]).read_text(encoding="utf-8")
    assert '"name":"socket_tip"' in module
    assert '"node":"arm"' in module
    assert '"role":' in module


def test_byte_limit_reports_actual_size(tmp_path):
    name = _write(tmp_path, b"")
    body = b"a" * (195_000 - name.stat().st_size + 1)
    with pytest.raises(GreenwareError, match=r"195,001 bytes, limit 195,000") as exc:
        _write(tmp_path, body)
    assert "far-level" in exc.value.next and "editable" in exc.value.next
