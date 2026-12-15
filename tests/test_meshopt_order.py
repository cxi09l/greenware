"""GPU order is a permutation inside the material, with the same answer in Rust and Python."""
from hashlib import sha256

import numpy as np
import pytest

from greenware import _native
from greenware.ops.build import build_bundle
from engines.common import ROOT


def test_checkout_install_and_custom_cache_supply_the_same_pinned_optimizer(tmp_path, monkeypatch):
    from base64 import b64decode
    import json
    from greenware.levels.meshopt import DIGEST, ENV, archive

    lock = json.loads((ROOT / "package-lock.json").read_bytes())["packages"]
    dep = lock["node_modules/meshoptimizer"]
    assert dep["version"] == lock[""]["devDependencies"]["meshoptimizer"] == "1.1.1"
    assert b64decode(dep["integrity"].removeprefix("sha512-")).hex() == DIGEST
    monkeypatch.delenv(ENV, raising=False)
    monkeypatch.setenv("npm_config_cache", str(tmp_path))
    expected = tmp_path / "_cacache/content-v2/sha512" / DIGEST[:2] / DIGEST[2:4] / DIGEST[4:]
    assert archive() == expected
    explicit = tmp_path / "meshoptimizer-1.1.1.tgz"
    monkeypatch.setenv(ENV, str(explicit))
    assert archive() == explicit


def test_the_workspace_is_not_a_node_installation(tmp_path, monkeypatch):
    import os
    from greenware.levels.meshopt import _node, GreenwareError

    monkeypatch.chdir(tmp_path)
    local = tmp_path / ("node.exe" if os.name == "nt" else "node")
    local.touch()
    local.chmod(0o755)
    assert os.access(local, os.X_OK)
    monkeypatch.setenv("PATH", os.pathsep.join([".", "", str(tmp_path), str(tmp_path / "bin" / "..")]))
    with pytest.raises(GreenwareError, match="needs Node"):
        _node()


def test_an_order_cannot_reverse_a_face_or_lose_duplicates():
    triangles = np.array([[1, 2, 3], [1, 3, 4], [1, 3, 4]], np.uint32)
    for wrong in (triangles[:, ::-1], triangles[[0, 0, 1]], triangles[:2]):
        with pytest.raises(ValueError, match="permutation"):
            _native.call("meshopt_order", triangles, wrong.copy())


def test_excess_vertex_work_keeps_the_better_order():
    base = np.arange(90, dtype=np.uint32).reshape(-1, 3)
    pairs = base.repeat(2, axis=0)
    poor = np.vstack([base, base])
    for a, b in ((pairs, poor), (poor, pairs)):
        result = _native.call("meshopt_order", a, b)
        assert result[:3].tolist() == ([90, 180, 90] if a is pairs else [180, 90, 90])
        np.testing.assert_array_equal(result[3:93][result[93:]].reshape(-1, 3), pairs)


def test_index_and_vertex_fetch_orders_are_identical_on_the_native_wheel(monkeypatch):
    def built(mode):
        monkeypatch.setenv("GREENWARE_NATIVE", mode)
        _, _, bundle = build_bundle(str(ROOT / "tests/fixtures/wharf_bollard.gw.py"))
        return {name: sha256(data).hexdigest() for name, data in bundle["files"].items() if name.endswith(".glb")}

    reference = built("0")
    assert len(reference) == 3
    successes = []
    if _native.capabilities()["available"]:
        extension = _native._load_extension()
        pair = np.array([[2, 4, 6], [1, 2, 3]], dtype=np.uint32)
        assert list(extension.meshopt_order(pair, pair))[:3] == [5, 5, 5]

        def track(name, original):
            def recorded(*args):
                result = original(*args)
                successes.append((name, list(result[:3])))
                return result
            monkeypatch.setattr(extension, name, recorded)

        for name in ("meshopt_run", "meshopt_order"):
            track(name, getattr(extension, name))
    assert built("1") == reference
    if _native.capabilities()["available"]:
        assert {name for name, _ in successes} == {"meshopt_run", "meshopt_order"}
        orders = [counts for name, counts in successes if name == "meshopt_order"]
        assert len(orders) >= 2
        print("Casting cache misses before, after and unique vertices", orders)
