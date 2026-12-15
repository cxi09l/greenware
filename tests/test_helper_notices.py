"""The files an author copies into an editor carry the reviewed software notices."""
from io import BytesIO
import json
from pathlib import Path
import re
import tarfile
from zipfile import ZipFile

import pytest

from helpers.three_ways import three_ways
from scripts import check_native, package_importers

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "src/greenware/engine-resources.zip"
SOFTWARE = ("LICENSE", "NOTICE")


def reviewed(name):
    return (ROOT / name).read_bytes().replace(b"\r\n", b"\n")


def test_every_project_export_includes_the_original_software_notices(workspace):
    default = three_ways("importers", out="kits")
    for name in SOFTWARE:
        assert (Path(default["unreal"]) / name).read_bytes() == reviewed(name)

    result = three_ways("importers", out="kits", all_helpers=True)
    for key in ("godot", "three", "roblox", "unreal", "unreal_probe", "unity"):
        for name in SOFTWARE:
            filename = name + ".md" if key == "unity" else name
            assert (Path(result[key]) / filename).read_bytes() == reviewed(name)
    unity = Path(result["unity"])
    guids = [re.search(r"(?m)^guid: ([0-9a-f]{32})$", p.read_text(encoding="utf-8"))[1]
             for p in unity.rglob("*.meta")]
    assert len(set(guids)) == len(guids)
    for name in SOFTWARE:
        assert (unity / (name + ".md.meta")).is_file()
    earcut = Path(result["three"]) / "THIRD_PARTY_NOTICES.txt"
    assert earcut.read_bytes() == reviewed("importers/greenware-three/THIRD_PARTY_NOTICES.txt")
    assert all(not list(Path(result[key]).glob("CC0*")) for key in ("unity", "three", "unreal"))

    # The notice follows the same preflight and preservation rules as the code.
    note = Path(result["godot"]) / "NOTICE"
    note.write_bytes(b"local credits")
    Path(result["blender"]).unlink()
    failed = three_ways("importers", out="kits", all_helpers=True)
    assert failed["error"]["code"] == "IMPORTER_CONFLICT"
    assert note.read_bytes() == b"local credits"
    assert not Path(result["blender"]).exists()


def test_standalone_packages_match_the_kit_and_keep_only_reviewed_three_files(tmp_path, monkeypatch):
    monkeypatch.setenv("npm_config_offline", "true")
    monkeypatch.setenv("npm_config_cache", str(tmp_path / "npm-cache"))
    # Use an independent copy with one unrelated file left by a previous local run.
    source = tmp_path / "editable"
    with ZipFile(ARCHIVE) as archive:
        for member in archive.namelist():
            if member.startswith("importers/"):
                archive.extract(member, source)
    source = source / "importers"
    (source / "greenware-three/local-debug.js").write_bytes(b"local")
    out = tmp_path / "delivery"
    _, unreal, packed = package_importers.write(source, out, npm=True)
    for name in SOFTWARE:
        assert (unreal / name).read_bytes() == reviewed(name)
    with tarfile.open(packed) as bundle:
        assert "package/local-debug.js" not in bundle.getnames()
        assert b"Copyright (c) 2024, Mapbox" in bundle.extractfile("package/THIRD_PARTY_NOTICES.txt").read()
        assert b"three" in bundle.extractfile("package/index.js").read()
        for name in SOFTWARE:
            assert bundle.extractfile("package/" + name).read() == reviewed(name)
    assert not (source / "greenware-three/LICENSE").exists()
    (unreal / "NOTICE").write_bytes(b"local credits")
    with pytest.raises(SystemExit, match="NOTICE"):
        package_importers.write(source, out, npm=False)
    assert (unreal / "NOTICE").read_bytes() == b"local credits"


@pytest.mark.parametrize("drop", [True, False])
@pytest.mark.parametrize("name", SOFTWARE)
def test_snapshot_cannot_omit_or_alter_helper_notice_copies(name, drop):
    packed = BytesIO()
    with ZipFile(ARCHIVE) as archive, ZipFile(packed, "w") as changed:
        assert archive.read(name) == reviewed(name)
        for member in archive.namelist():
            if member != name:
                changed.writestr(member, archive.read(member))
            elif not drop:
                changed.writestr(name, b"stale")
    lock = json.loads((ROOT / "package-lock.json").read_bytes())["packages"]
    with pytest.raises(RuntimeError, match=name):
        check_native._verify_helpers(packed.getvalue(), lock)


def test_standalone_python_helpers_exclude_local_files_and_fail_if_incomplete(tmp_path):
    with ZipFile(ARCHIVE) as archive:
        for member in archive.namelist():
            if member.startswith("importers/"):
                archive.extract(member, tmp_path)
    source = tmp_path / "importers"
    unreal = source / "greenware-unreal/greenware_unreal"
    blender = source / "greenware-blender/greenware_blender"
    for folder in (blender, unreal):
        (folder / "local.py").write_text("# scratch")
    addon, packaged = package_importers.write(source, tmp_path / "delivery", npm=False)
    assert not (packaged / "local.py").exists()
    with ZipFile(addon) as archive:
        assert "greenware_blender/local.py" not in archive.namelist()
    (unreal / "actions.py").unlink()
    with pytest.raises(SystemExit, match="actions.py"):
        package_importers.write(source, tmp_path / "incomplete", npm=False)
    assert not (tmp_path / "incomplete").exists()
