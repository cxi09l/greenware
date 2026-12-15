"""Both ways of exporting the optional Blender add-on include its source and terms."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import greenware
from scripts import package_importers

ROOT = Path(__file__).resolve().parents[1]
BLENDER = "importers/greenware-blender/greenware_blender/"
GPL3 = "8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903"


def test_source_and_license_for_the_optional_addon_travel_together(tmp_path, monkeypatch):
    with ZipFile(ROOT / "src/greenware/engine-resources.zip") as archive:
        expected = {name.removeprefix(BLENDER): archive.read(name)
                    for name in archive.namelist() if name.startswith(BLENDER)}
        archive.extractall(tmp_path / "kit")
    assert sha256(expected["COPYING"]).hexdigest() == GPL3
    assert expected["LICENSE-APACHE"] == (ROOT / "LICENSE").read_bytes().replace(b"\r\n", b"\n")
    assert b"SPDX-License-Identifier: GPL-3.0-or-later" in expected["__init__.py"]
    notice = expected["NOTICE"].decode()
    for required in ("GPL-3.0-or-later", "Apache-2.0", "Copyright 2026 Greenware contributors"):
        assert required in notice
    for path in (ROOT / "importers/shared").glob("*.py"):
        assert path.name in notice
        assert expected[path.name] == path.read_bytes().replace(b"\r\n", b"\n")
    assert {p.name for p in (ROOT / BLENDER).glob("*.py")} <= set(expected)
    monkeypatch.setenv("GREENWARE_IMPORTERS", str(tmp_path / "kit/importers"))
    installed = greenware.importers(out=str(tmp_path / "wheel"))
    separate, unreal = package_importers.write(ROOT / "importers", tmp_path / "checkout", npm=False)
    for addon in (installed.blender, separate):
        with ZipFile(addon) as archive:
            assert sorted(archive.namelist()) == sorted("greenware_blender/" + name for name in expected)
            for name, data in expected.items():
                assert archive.read("greenware_blender/" + name).replace(b"\r\n", b"\n") == data
    for location in (Path(installed.unreal), unreal):
        assert not (location / "COPYING").exists()
        assert (location / "LICENSE").read_bytes() == expected["LICENSE-APACHE"]
