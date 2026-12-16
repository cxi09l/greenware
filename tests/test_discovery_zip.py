"""Installed discovery must work without extracting engine code."""
from zipfile import ZipFile

import pytest

from greenware import engine_resources
from greenware.guide.catalog import capabilities_report
from greenware.matrix import engines


@pytest.mark.parametrize("shared", [False, True])
def test_read_only_wheel_discovery(tmp_path, monkeypatch, shared):
    monkeypatch.delenv("GREENWARE_IMPORTERS", raising=False)
    monkeypatch.setattr(engines, "REPO", tmp_path)
    monkeypatch.setattr(engine_resources, "__file__", str(tmp_path / "engine_resources.py"))
    monkeypatch.setattr(engine_resources, "packaged_root", lambda: pytest.fail("extracted resources"))
    monkeypatch.setattr(engines, "engine_path", lambda name: tmp_path)
    archive = tmp_path / "engine-resources.zip"
    with ZipFile(archive, "w") as data:
        if shared:
            data.writestr("importers/shared/file", "")
        data.writestr("importers/greenware-unity/Editor/MatrixReceipt.cs", "")
    report = capabilities_report()
    assert report["importers"] is shared
    assert ("unity" in report["targets"]["runnable"]) is shared
    assert "blender" not in report["targets"]["runnable"]
    archive.unlink()
    override = tmp_path / "custom"
    (override / "shared").mkdir(parents=True)
    (override / "greenware-blender").mkdir()
    (override / "greenware-blender/receipt.py").touch()
    monkeypatch.setenv("GREENWARE_IMPORTERS", str(override))
    report = capabilities_report()
    assert "blender" in report["targets"]["runnable"]
    assert "unity" not in report["targets"]["runnable"]
