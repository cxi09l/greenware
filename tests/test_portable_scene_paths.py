"""Exercise two Mac filesystem behaviours even on a case-sensitive host."""
from contextlib import contextmanager
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from greenware.errors import GreenwareError
from greenware.ops import permissions
from greenware.ops.scene import _asset_path
from helpers import three_ways as tw
from test_trust_gate import home, received


@pytest.mark.parametrize("name", ["LAMP.gw.py", "Props/lamp.gw.py"])
def test_scene_requires_exact_on_disk_spelling_even_if_lookup_succeeds(tmp_path, monkeypatch, name):
    # APFS opens the file and resolves the path without correcting the spelling.
    root = tmp_path.resolve()
    target = root / name
    target.parent.mkdir(exist_ok=True)
    target.touch()
    real_iterdir = Path.iterdir

    def entries(path):
        if path == root:
            return iter([root / name.split("/")[0].lower()])
        return real_iterdir(path)

    monkeypatch.setattr(Path, "iterdir", entries)
    with pytest.raises(GreenwareError) as error:
        _asset_path(root, name)
    assert error.value.code == "NO_PROGRAM" and name in error.value.message


def test_approved_check_resolves_the_snapshot_like_the_program(received, monkeypatch):
    bundle, marker = received
    review = permissions.trust(bundle=str(bundle))
    permissions.trust(bundle=str(bundle), revision=review.revision)

    @contextmanager
    def aliased_temp(**kwargs):
        # A different spelling of the same private directory, like /var and /private/var.
        with TemporaryDirectory(**kwargs) as folder:
            nested = Path(folder) / "nested"
            nested.mkdir()
            yield str(nested / "..")

    monkeypatch.setattr(import_module("greenware.ops.check"), "TemporaryDirectory", aliased_temp)
    result = tw.sdk("check", bundle=str(bundle))
    assert result.get("ok") and marker.is_file(), result
