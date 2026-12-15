"""the importers that load the shared helpers carry their own copies.

Blender's add-on and Unreal's `greenware_unreal` loaded `greenware_glb`, `greenware_switch` and `greenware_roles`
from `importers/shared`, which only the repository's own harness puts on Python's path: installed, Blender's
File > Import failed with `ModuleNotFoundError: greenware_glb`. Each package now carries every shared helper,
copied by `scripts/package_importers.py` and loaded by relative import, and these tests keep the copies the same as
their sources."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "importers" / "shared"
PACKAGES = {
    "blender": ROOT / "importers" / "greenware-blender" / "greenware_blender",
    "unreal": ROOT / "importers" / "greenware-unreal" / "greenware_unreal",
}
SCRIPT = ROOT / "scripts" / "package_importers.py"


def _helpers() -> list[str]:
    names = sorted(p.name for p in SHARED.glob("*.py"))
    assert {"greenware_glb.py", "greenware_roles.py", "greenware_switch.py"} <= set(names), names
    return names


@pytest.mark.parametrize("engine", sorted(PACKAGES))
def test_each_package_carries_every_shared_helper_unchanged(engine):
    package = PACKAGES[engine]
    for name in _helpers():
        copy = package / name
        assert copy.is_file(), f"{engine} lacks {name}: run scripts/package_importers.py"
        assert copy.read_bytes() == (SHARED / name).read_bytes(), f"{engine}'s {name} differs from importers/shared"


@pytest.mark.parametrize("engine", sorted(PACKAGES))
def test_each_package_loads_its_own_copies(engine):
    """Never `from greenware_glb import ...`, which reaches whatever is on the path; always the package's own."""
    modules = [Path(n).stem for n in _helpers()]
    for source in PACKAGES[engine].glob("*.py"):
        text = source.read_text(encoding="utf-8")
        for module in modules:
            absolute = re.findall(rf"^\s*(?:from {module} import|import {module}\b)", text, re.M)
            assert not absolute, f"{source.name} imports {module} from the path, not its own copy"


def test_the_check_mode_finds_a_copy_that_drifted(tmp_path):
    """`--check` fails, naming the file, when a package's copy differs from its source; it changes nothing."""
    importers = tmp_path / "importers"
    for engine, package in PACKAGES.items():
        dest = importers / package.parent.name / package.name
        dest.mkdir(parents=True)
        for f in package.glob("*.py"):
            (dest / f.name).write_bytes(f.read_bytes())
    (importers / "shared").mkdir()
    for f in SHARED.glob("*.py"):
        (importers / "shared" / f.name).write_bytes(f.read_bytes())
    ok = subprocess.run([sys.executable, str(SCRIPT), "--importers", str(importers), "--check"],
                        capture_output=True, text=True)
    assert ok.returncode == 0, ok.stdout + ok.stderr
    drifted = importers / "greenware-unreal" / "greenware_unreal" / "greenware_switch.py"
    drifted.write_text(drifted.read_text(encoding="utf-8") + "\n# edited by hand\n", encoding="utf-8")
    bad = subprocess.run([sys.executable, str(SCRIPT), "--importers", str(importers), "--check"],
                         capture_output=True, text=True)
    assert bad.returncode != 0 and "greenware_unreal" in bad.stdout + bad.stderr, bad.stdout + bad.stderr
    assert "# edited by hand" in drifted.read_text(encoding="utf-8")  # --check changes nothing


def test_the_script_writes_the_distributables_outside_dist(tmp_path):
    out = tmp_path / "packages"
    run = subprocess.run([sys.executable, str(SCRIPT), "--out", str(out), "--no-npm"], capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr
    with zipfile.ZipFile(out / "greenware-blender.zip") as z:
        names = set(z.namelist())
    want = {f"greenware_blender/{n}" for n in ("__init__.py", "importer.py", *_helpers())}
    assert want <= names and not [n for n in names if "__pycache__" in n], sorted(names)
    unreal = out / "greenware-unreal" / "greenware_unreal"
    assert {p.name for p in unreal.glob("*.py")} >= {"__init__.py", "importer.py", *_helpers()}
    assert not (ROOT / "dist" / "greenware-blender.zip").exists()


def _tree(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def test_repacking_keeps_local_edits_and_matches_the_importers_operation(tmp_path, monkeypatch):
    import greenware
    from scripts import package_importers

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    out = tmp_path / "packages"
    greenware.importers(out=str(out))
    before = _tree(out)
    package_importers.write(ROOT / "importers", out, npm=False)
    assert _tree(out) == before

    # Keep project-only files. A conflicting Unreal edit must stop even an unrelated ZIP write.
    unreal = out / "greenware-unreal" / "greenware_unreal"
    (unreal / "artist.py").write_text("# local tool")
    (unreal / "importer.py").write_text("# project-specific importer")
    (out / "greenware-blender.zip").unlink()
    edited = _tree(out)
    with pytest.raises(SystemExit, match="importer.py"):
        package_importers.write(ROOT / "importers", out, npm=False)
    assert _tree(out) == edited


def test_a_modified_blender_package_is_not_replaced(tmp_path):
    from scripts import package_importers

    out = tmp_path / "packages"
    out.mkdir()
    (out / "greenware-blender.zip").write_bytes(b"local changes")
    before = _tree(out)
    with pytest.raises(SystemExit, match="greenware-blender.zip"):
        package_importers.write(ROOT / "importers", out, npm=False)
    assert _tree(out) == before


OVERLAPS = ["importers", "work/../importers", "importers/greenware-blender", "."]
if os.name == "nt":
    OVERLAPS.append("IMPORTERS")  # Windows paths ignore case


@pytest.mark.parametrize("out", OVERLAPS)
def test_an_output_that_overlaps_the_importers_is_refused_before_anything_is_written(tmp_path, out):
    """`--out` set to the importers' own folder made the Unreal destination the Unreal source,
    which the packager removed, then exited 0. Any overlap, in either direction and however it is spelled, is now
    refused before an output is opened or a folder removed."""
    shutil.copytree(ROOT / "importers", tmp_path / "importers",
                    ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
    (tmp_path / "work").mkdir()
    before = _tree(tmp_path)
    run = subprocess.run([sys.executable, str(SCRIPT), "--importers", "importers", "--out", out, "--no-npm"],
                         cwd=tmp_path, capture_output=True, text=True)
    assert run.returncode != 0 and "overlaps" in run.stdout + run.stderr, (out, run.stdout + run.stderr)
    assert _tree(tmp_path) == before, out


def _link_folder(link: Path, target: Path) -> None:
    """A directory link: a junction on Windows (no special rights needed), a symlink elsewhere."""
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def test_a_link_inside_the_output_that_reaches_the_importers_is_refused(tmp_path):
    """The output folder itself was apart from the importers, but a link beneath it,
    `packages/greenware-unreal`, led to the importers' own Unreal folder, so the package destination was the source.
    Each folder and file the packager writes is resolved and checked before it opens or removes anything."""
    shutil.copytree(ROOT / "importers", tmp_path / "importers",
                    ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
    (tmp_path / "packages").mkdir()
    _link_folder(tmp_path / "packages" / "greenware-unreal", tmp_path / "importers" / "greenware-unreal")
    before = _tree(tmp_path / "importers")
    run = subprocess.run([sys.executable, str(SCRIPT), "--importers", "importers", "--out", "packages", "--no-npm"],
                         cwd=tmp_path, capture_output=True, text=True)
    assert run.returncode != 0 and "overlaps" in run.stdout + run.stderr, run.stdout + run.stderr
    assert _tree(tmp_path / "importers") == before
    assert not (tmp_path / "packages" / "greenware-blender.zip").exists()
