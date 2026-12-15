"""The stable output folder exposes one verified build to SDK and matrix readers."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event

import pytest

from greenware import GreenwareError, build, matrix
from greenware.bundle.frame import from_gltf
from greenware.bundle.glb import write_glb
from greenware.bundle.ids import fingerprint
from greenware.bundle.read import read_bundle, read_level
from greenware.bundle.write import make_bundle, write_bundle
from greenware.draw.merge import Level
from greenware.ops.build import build_bundle

PROGRAM = "programs/box.gw.py"


@pytest.mark.parametrize("boundary", ["stage", "first_backup", "box.glb", "box.gw.json", "box.recipe.json", "commit"])
def test_failed_publish_restores_ordinary_paths(workspace, monkeypatch, boundary):
    result = build(PROGRAM)
    folder = Path(result.bundle)
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    real_replace = os.replace

    def sharing_violation(src, dst):
        source, target = Path(src), Path(dst)
        phase = None
        if source.name == "pending":
            phase = "stage"
        elif target.parent.name == "backup" and target.name == "box.files.json":
            phase = "first_backup"
        elif source.parent.name == "new":
            phase = target.name
        elif target.name == "retired":
            phase = "commit"
        if phase == boundary:
            raise PermissionError(f"interruption at {boundary}")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", sharing_violation)
    with pytest.raises(GreenwareError, match="BUNDLE_WRITE_FAILED"):
        build(PROGRAM, params={"width": 0.6})
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before
    assert read_bundle(folder).generation == result.bundle_generation


def test_next_process_recovers_after_writer_dies(workspace):
    result = build(PROGRAM)
    script = """
from pathlib import Path
import os
from greenware import build
replace = os.replace
def die_after_glb(src, dst):
    replace(src, dst)
    if Path(src).parent.name == "new" and Path(dst).name == "box.glb":
        os._exit(37)
os.replace = die_after_glb
build('programs/box.gw.py', params={'width': .8})
"""
    crashed = subprocess.run([sys.executable, "-c", script], timeout=30)
    assert crashed.returncode == 37
    from greenware.bundle.read import inspect_changed_geometry

    with pytest.raises(GreenwareError, match="BUNDLE_RECOVERY_REQUIRED"):
        with inspect_changed_geometry(result.bundle):
            pytest.fail("a diagnostic must not repair its input")
    bundle = read_bundle(result.bundle)
    assert bundle.generation == result.bundle_generation
    assert bundle.bounds()[1][0] == pytest.approx(0.2)
    assert build(PROGRAM, params={"width": 0.8}).bundle_generation != bundle.generation


def test_overlapping_builds_return_whole_generations(workspace):
    with ThreadPoolExecutor(3) as pool:
        builds = list(pool.map(lambda width: build(PROGRAM, params={"width": width}), [0.4, 0.5, 0.6]))
    bundle = read_bundle(builds[0].bundle)
    published = next(b for b in builds if b.bundle_generation == bundle.generation)
    assert bundle.sidecar["source"] == published.source
    assert bundle.bounds()[1][0] == pytest.approx(published.bounds.max[0])


def test_matrix_keeps_generation_pinned_through_native_read(workspace, monkeypatch):
    from greenware.bundle import write
    from greenware.matrix import run
    from helpers.stand_in import comparison, loaded

    first = build(PROGRAM)
    reader_started = Event()
    writer_ready = Event()
    real_session = write.bundle_session

    def signal_writer(folder):
        writer_ready.set()
        return real_session(folder)

    def native_read(engine, folder, out):
        reader_started.set()
        assert writer_ready.wait(20)
        side = json.loads((folder / "box.gw.json").read_bytes())
        assert side["source"] == first.source
        out.mkdir(parents=True, exist_ok=True)
        _, (primitive,) = read_level(folder / "box.glb")
        corners = primitive.indices.reshape(-1)
        return {
            "corners": {
                "position": from_gltf(primitive.positions[corners]).tolist(),
                "normal": from_gltf(primitive.normals[corners]).tolist(),
                "uv": {str(i): uv[corners].tolist() for i, uv in {0: primitive.uv0, **primitive.uv_sets}.items()},
                "material": [primitive.material] * (len(corners) // 3),
            },
            "asset": "box", "levels": [{"level": 0, "triangles": 12, "materials": ["wood"]}],
            "bounds": {"min": [-.2, -.15, 0], "max": [.2, .15, .2]}, "picture": "picture.png",
            "loaded": loaded(folder),  # what a real importer reports from inside the engine
            **comparison(engine, folder, out),
        }, 0.0

    monkeypatch.setattr(run, "run_engine", native_read)
    monkeypatch.setattr(write, "bundle_session", signal_writer)
    with ThreadPoolExecutor(2) as pool:
        reader = pool.submit(matrix, first.bundle, ["blender"])
        assert reader_started.wait(20)
        writer = pool.submit(build, PROGRAM, {"width": 0.8})
        report = reader.result(timeout=30)
        updated = writer.result(timeout=30)
    assert report.bundle_generation == first.bundle_generation and report.ok
    receipt = json.loads(Path(report.engines[0].receipt).read_bytes())
    assert receipt["bundle_generation"] == first.bundle_generation
    assert read_bundle(first.bundle).generation == updated.bundle_generation != report.bundle_generation


@pytest.mark.parametrize("member", ["box.glb", "box.gw.json", "box.gw.py", "box.parts.json", "box.recipe.json"])
def test_any_changed_member_fails_validation(workspace, member):
    folder = Path(build(PROGRAM).bundle)
    path = folder / member
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(GreenwareError, match="BAD_BUNDLE"):
        read_bundle(folder)


def test_new_bundle_requires_its_inventory(workspace):
    folder = Path(build(PROGRAM).bundle)
    (folder / "box.files.json").unlink()
    with pytest.raises(GreenwareError, match="BAD_BUNDLE"):
        read_bundle(folder)


def _inventory(folder):
    files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir() if p.name != "box.files.json"}
    (folder / "box.files.json").write_text(json.dumps({"greenware": "files-1", "asset": "box", "files": files}),
                                           encoding="utf-8")


@pytest.mark.parametrize("level_name", ["../elsewhere.glb", "elsewhere.glb", "C:/elsewhere.glb", "box.2.glb"])
def test_level_names_are_scoped_and_ordered(workspace, level_name):
    folder = workspace / "legacy-box"
    folder.mkdir()
    side = {"greenware": "sidecar-1", "asset": "box", "files": "box.files.json", "levels": [{"file": level_name}]}
    (folder / "box.gw.json").write_text(json.dumps(side), encoding="utf-8")
    _inventory(folder)
    with pytest.raises(GreenwareError, match="level 0 has the wrong filename"):
        read_bundle(folder)


def test_legacy_generation_and_every_level_pointer(workspace):
    folder = workspace / "legacy-box"
    folder.mkdir()
    _, _, built = build_bundle(PROGRAM)
    prims = built["glb_levels"][0]
    # The original four-file writer had these sidecar semantics and a GLB-to-sidecar link.
    side = {k: v for k, v in built["sidecar"].items() if k not in {"files", "recipe", "output_id"}}
    side["fingerprint"] = fingerprint([prims], side)
    original = json.dumps(side).encode()

    def glb_for(side_bytes, filename="box.gw.json"):
        pointer = {"sidecar": filename, "sha256": hashlib.sha256(side_bytes).hexdigest()}
        return write_glb("box", prims, {"greenware": pointer})

    for filename in ("box.gw.py", "box.parts.json"):
        (folder / filename).write_bytes(built["files"][filename])
    (folder / "box.gw.json").write_bytes(original)
    (folder / "box.glb").write_bytes(glb_for(original))
    with pytest.raises(GreenwareError, match="has no file inventory"):
        read_bundle(folder)

    side["files"] = "box.files.json"
    side["levels"].append({"file": "box.1.glb", "triangles": 12})
    changed = json.dumps(side).encode()
    (folder / "box.gw.json").write_bytes(changed)
    (folder / "box.glb").write_bytes(glb_for(changed))
    for invalid in (glb_for(original), glb_for(changed, "another.gw.json")):
        (folder / "box.1.glb").write_bytes(invalid)
        _inventory(folder)
        with pytest.raises(GreenwareError, match="box.1.glb points to a different sidecar"):
            read_bundle(folder)
    (folder / "box.1.glb").write_bytes(glb_for(changed))
    _inventory(folder)
    assert len(read_bundle(folder).levels) == 2


def test_new_generation_retires_previous_owned_members_only(workspace):
    record, levels, _ = build_bundle(PROGRAM)
    source = Path(PROGRAM).read_text(encoding="utf-8")
    two_levels = make_bundle(record, [*levels, Level(1, levels[0].primitives)], source,
                             inputs={"data/example.txt": b"source input"})
    folder = workspace / "export" / "box"
    write_bundle(two_levels, folder)
    personal = folder / "readme.txt"
    personal.write_text("user notes", encoding="utf-8")
    assert len(read_bundle(folder).levels) == 2
    changed = bytearray((folder / "box.1.glb").read_bytes())
    changed[-4] ^= 1
    (folder / "box.1.glb").write_bytes(changed)
    with pytest.raises(GreenwareError, match="box.1.glb differs"):
        read_bundle(folder)
    build(PROGRAM, out=str(folder.parent))
    assert not (folder / "box.1.glb").exists() and not (folder / "data/example.txt").exists()
    assert personal.read_text(encoding="utf-8") == "user notes"
    assert len(read_bundle(folder).levels) == 1


def test_offline_diagnostics_allow_only_changed_geometry(workspace):
    from greenware.bundle.read import inspect_changed_geometry, parse_glb

    folder = Path(build(PROGRAM).bundle)
    level = folder / "box.glb"
    _, _, built = build_bundle(PROGRAM, {"width": 0.7})
    doc, _ = parse_glb(level.read_bytes())
    extras = doc["asset"]["extras"]
    level.write_bytes(write_glb("box", built["glb_levels"][0], extras))
    with inspect_changed_geometry(folder) as (bundle, changed):
        assert changed == ("box.glb",)
        assert bundle.bounds()[1][0] == pytest.approx(.35)
    with pytest.raises(GreenwareError):
        read_bundle(folder)
    program = folder / "box.gw.py"
    original = program.read_bytes()
    program.write_bytes(original + b"# changed")
    with pytest.raises(GreenwareError, match="box.gw.py differs"):
        with inspect_changed_geometry(folder):
            pytest.fail("unverified source accepted")
    program.write_bytes(original)
    extras["greenware"]["sha256"] = "0" * 64
    level.write_bytes(write_glb("box", built["glb_levels"][0], extras))
    with pytest.raises(GreenwareError, match="different sidecar"):
        with inspect_changed_geometry(folder):
            pytest.fail("wrong GLB-sidecar link accepted")


def test_rebuild_repairs_corrupt_inventory_without_removing_unrelated_files(workspace):
    folder = Path(build(PROGRAM).bundle)
    (folder / "box.files.json").write_text("{}", encoding="utf-8")
    note = folder / "note.txt"
    note.write_text("keep", encoding="utf-8")
    with pytest.raises(GreenwareError, match="BAD_BUNDLE"):
        read_bundle(folder)
    result = build(PROGRAM, params={"width": 0.8})
    assert read_bundle(folder).generation == result.bundle_generation
    assert note.read_text(encoding="utf-8") == "keep"


def _source_with_input(root, name):
    root.mkdir()
    data = root / name
    data.parent.mkdir(parents=True, exist_ok=True)
    data.write_bytes(name.encode())
    program = root / "box.gw.py"
    script = Path(PROGRAM).read_text(encoding="utf-8")
    program.write_text(
        f'# /// script\n# [tool.greenware]\n# inputs = [{json.dumps(name)}]\n# ///\n' + script,
        encoding="utf-8",
    )
    return str(program)


def _bundle_tree(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.mark.parametrize(("old", "new"), [
    ("sizes.txt", "Sizes.txt"), ("palette", "palette/main.json"), ("palette/main.json", "palette"),
])
def test_rename_and_change_file_shape(workspace, old, new, monkeypatch):
    a = _source_with_input(workspace / "first", old)
    b = _source_with_input(workspace / "second", new)
    first = build(a)
    folder = Path(first.bundle)
    before = _bundle_tree(folder)
    replace = os.replace

    def fail_commit(src, dst):
        if Path(dst).name == "retired":
            raise PermissionError("commit interrupted")
        replace(src, dst)

    with monkeypatch.context() as m:
        m.setattr(os, "replace", fail_commit)
        with pytest.raises(GreenwareError, match="BUNDLE_WRITE_FAILED"):
            build(b)
    assert _bundle_tree(folder) == before  # including exact case on Windows
    assert read_bundle(folder).generation == first.bundle_generation
    second = build(b)
    names = _bundle_tree(folder)
    assert old not in names and names[new] == new.encode()
    assert read_bundle(folder).generation == second.bundle_generation


@pytest.mark.parametrize(("old", "new"), [
    ("sizes.txt", "Sizes.txt"), ("palette", "palette/pigments/main.json"), ("palette/pigments/main.json", "palette"),
])
def test_process_death_recovers_exact_previous_file_names(workspace, old, new):
    first_program = _source_with_input(workspace / "first", old)
    new_program = _source_with_input(workspace / "second", new)
    first = build(first_program)
    folder = Path(first.bundle)
    before = _bundle_tree(folder)
    script = """
from pathlib import Path
import os, sys
from greenware import build
replace = os.replace
def die_before_commit(src, dst):
    if Path(dst).name == "retired":
        os._exit(38)
    replace(src, dst)
os.replace = die_before_commit
build(sys.argv[1])
"""
    crashed = subprocess.run([sys.executable, "-c", script, new_program], timeout=30)
    assert crashed.returncode == 38
    assert read_bundle(folder).generation == first.bundle_generation
    assert _bundle_tree(folder) == before
    assert read_bundle(build(new_program).bundle).generation != first.bundle_generation


@pytest.mark.parametrize(("old", "new", "other", "content"), [
    ("palette/one.txt", "palette", "palette/my-notes.txt", b"untracked"),
    ("palette/one.txt", "palette", "palette/one.txt", b"user changes"),
    ("sizes.txt", "Sizes.txt", "sizes.txt", b"edited size"),
    ("another.txt", "palette", "palette", b"user file"),
    ("another.txt", "palette/one.txt", "palette", b"user file in the way"),
    ("palette/one.txt", "Palette/two.txt", "other.txt", b"keep"),
])
def test_publication_conflicts_preserve_local_contents(workspace, old, new, other, content, monkeypatch):
    first_source = _source_with_input(workspace / "first", old)
    new_source = _source_with_input(workspace / "second", new)
    folder = Path(build(first_source).bundle)
    path = folder / other
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(content)
    before = _bundle_tree(folder)
    def never_start(*args):
        pytest.fail("a user file conflict should be found before live publication")

    from greenware.bundle import storage
    monkeypatch.setattr(storage, "_replace", never_start)
    with pytest.raises(GreenwareError, match="BUNDLE_FILE_CONFLICT"):
        build(new_source)
    assert _bundle_tree(folder) == before


def test_recover_interrupted_previous_writer_after_file_to_directory_change(workspace):
    source = _source_with_input(workspace / "old", "palette")
    first = build(source)
    folder = Path(first.bundle).resolve()
    before = _bundle_tree(folder)
    # Reconstruct the journal left by the older per-file writer with this specific path change.
    journal = folder.parent / ".box.greenware-publish"
    (journal / "backup").mkdir(parents=True)
    os.replace(folder / "palette", journal / "backup/palette")
    (folder / "palette/pigments").mkdir(parents=True)
    (folder / "palette/pigments/main.json").write_bytes(b"interrupted")
    (journal / "previous.json").write_text(json.dumps({"palette": True, "palette/pigments/main.json": False}))
    assert read_bundle(folder).generation == first.bundle_generation
    assert _bundle_tree(folder) == before
