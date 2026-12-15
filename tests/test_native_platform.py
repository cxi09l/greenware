"""The wheel check and Greenware's loader must both handle the target system."""
from types import SimpleNamespace

import pytest

from greenware import _native
from scripts import check_native


@pytest.mark.parametrize("system", ["win32", "linux", "darwin"])
def test_an_installed_extension_is_discoverable_and_a_plain_install_falls_back(system, monkeypatch):
    monkeypatch.setattr(_native, "sys", SimpleNamespace(platform=system))
    monkeypatch.setattr(_native, "_load_extension", _native._load_extension.__wrapped__)
    extension = object()
    monkeypatch.setattr(_native, "import_module", lambda name: extension if name == _native.MODULE else None)
    assert _native._load_extension() is extension

    def no_wheel(name):
        raise ModuleNotFoundError(name=name)

    monkeypatch.setattr(_native, "import_module", no_wheel)
    assert _native._load_extension() is None


def test_wheel_labels_must_agree_and_include_an_installable_platform_tag():
    from packaging.tags import Tag

    arm = Tag("cp311", "abi3", "macosx_11_0_arm64")
    intel = Tag("cp311", "abi3", "macosx_10_12_x86_64")
    latest = Tag("cp313", "cp313", "macosx_11_0_arm64")
    filename = f"greenware-0.0.0-{arm}.whl"
    check_native.verify_tags(filename, [str(arm)], supported={arm, latest})
    for tags, supported in (([], {arm}), ([str(intel)], {arm, intel}), ([str(arm)], {intel})):
        with pytest.raises(RuntimeError):
            check_native.verify_tags(filename, tags, supported=supported)
    with pytest.raises(RuntimeError, match="stable ABI"):
        check_native.verify_tags(f"greenware-0.0.0-{latest}.whl", [str(latest)], supported={latest})
