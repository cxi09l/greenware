"""Separate author revisions, the native recipe, the engine output and exact delivered files."""
import json
import os
import py_compile
import shutil
from pathlib import Path

import pytest

from greenware import GreenwareError
from greenware.bundle.glb import ROLE_LOOK
from greenware.bundle.ids import output_id, source_id
from greenware.bundle.read import read_bundle
from greenware.ops.build import build
from greenware.run import recipe as recipe_module


def test_only_the_interpreters_own_sysconfig_table_is_builtin(tmp_path, monkeypatch):
    import sys
    from types import ModuleType

    stdlib = tmp_path / "python"
    source = tmp_path / "programs"
    stdlib.mkdir()
    source.mkdir()
    monkeypatch.setattr(sys, "_stdlib_dir", str(stdlib), raising=False)
    loaded = set(sys.modules)
    for name, folder in (("_sysconfigdata__sample", stdlib), ("_sysconfigdata__sibling", source),
                         ("_sysconfigdata__other", tmp_path), ("vendor_table", stdlib)):
        module = ModuleType(name)
        path = folder / (name + ".py")
        path.write_text("# inspected only")
        module.__file__ = str(path)
        monkeypatch.setitem(sys.modules, name, module)
    local, outside = recipe_module.imported_inputs(source / "truck.gw.py", loaded)
    assert local == ["_sysconfigdata__sibling.py"]
    assert outside == ["_sysconfigdata__other", "vendor_table"]


def test_sibling_revision_and_clean_rebuild(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    program = root / "prop.gw.py"
    program.write_text(
        "from greenware import Asset, box\nimport dimensions\n"
        "def build(p):\n    a = Asset('prop')\n"
        "    a.part(box(dimensions.WIDTH, .2, .1), group='base', material='wood')\n"
        "    return a\n", encoding="utf-8",
    )
    helper = root / "dimensions.py"
    helper.write_text("WIDTH = .40\n", encoding="utf-8")
    first = build(str(program), out=str(tmp_path / "out"))
    py_compile.compile(str(helper), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
    original_time = helper.stat().st_mtime_ns
    helper.write_text("WIDTH = .65\n", encoding="utf-8")
    os.utime(helper, ns=(original_time, original_time))  # same size and cache timestamp as the old revision
    second = build(str(program), out=str(tmp_path / "out"))
    assert second.source != first.source
    assert second.recipe_id != first.recipe_id
    assert second.output_id != first.output_id
    assert second.bounds.max[0] - second.bounds.min[0] == pytest.approx(.65)
    detached = tmp_path / "detached"
    shutil.copytree(second.bundle, detached)
    root.rename(tmp_path / "no-original-program")
    rebuilt = build(str(detached / "prop.gw.py"), out=str(tmp_path / "replayed"))
    assert (rebuilt.source, rebuilt.recipe_id, rebuilt.output_id, rebuilt.fingerprint) == (
        second.source, second.recipe_id, second.output_id, second.fingerprint,
    )


def test_declared_data_nested_modules_and_script_lock(tmp_path):
    tools = tmp_path / "pieces"
    tools.mkdir()
    (tools / "__init__.py").write_text("from .sizes import width\n", encoding="utf-8")
    (tools / "sizes.py").write_text(
        "from pathlib import Path\ndef width():\n    return float(Path('width.txt').read_text())",
        encoding="utf-8",
    )
    data = tmp_path / "width.txt"
    data.write_bytes(b"0.6")
    program = tmp_path / "prop.gw.py"
    program.write_text(
        '# /// script\n# requires-python = ">=3.11"\n# dependencies = []\n'
        '# [tool.greenware]\n# inputs = ["width.txt"]\n# ///\n'
        "from greenware import Asset, box\nfrom pieces import width\n"
        "def build(p):\n    a = Asset('prop')\n"
        "    a.part(box(width(), .2, .1), group='base', material='wood')\n    return a\n",
        encoding="utf-8",
    )
    lock = tmp_path / "prop.gw.py.lock"
    lock.write_bytes(b"version = 1\nrevision = 3\n")
    first = build(str(program), out=str(tmp_path / "out"))
    bundle = Path(first.bundle)
    recipe = json.loads((bundle / "prop.recipe.json").read_bytes())
    assert set(recipe["files"]) == {"pieces/__init__.py", "pieces/sizes.py", "width.txt", "prop.gw.py.lock"}
    assert recipe["lock"] == lock.name and recipe["mode"] == "native-observed"
    assert recipe["requires_python"] == ">=3.11"
    assert recipe["id"] == first.recipe_id and recipe["source"] == first.source
    assert {"numpy", "pydantic"} <= recipe["toolchain"]["packages"].keys()
    assert recipe["toolchain"]["greenware"] and recipe["toolchain"]["python"]
    assert set(read_bundle(bundle).sidecar).issuperset({"source", "output_id", "recipe"})
    lock.write_bytes(lock.read_bytes() + b"# a different resolution record\n")
    relocked = build(str(program), out=str(tmp_path / "relocked"))
    assert relocked.recipe_id != first.recipe_id
    assert relocked.source == first.source and relocked.output_id == first.output_id
    data.write_bytes(b"0.8")
    changed = build(str(program), out=str(tmp_path / "changed"))
    assert changed.source != first.source and changed.output_id != first.output_id
    detached = tmp_path / "elsewhere"
    shutil.copytree(bundle, detached)
    data.unlink()
    rebuilt = build(str(detached / program.name), out=str(tmp_path / "replayed"))
    assert rebuilt.recipe_id == first.recipe_id and rebuilt.output_id == first.output_id


def test_comment_changes_source_only_and_material_changes_output(workspace, monkeypatch):
    program = workspace / "programs/box.gw.py"
    initial = build(str(program))
    params = json.loads((Path(initial.bundle) / "box.parts.json").read_bytes())["params"]
    assert source_id(program.read_text(encoding="utf-8"), params) == initial.source
    program.write_bytes(program.read_bytes() + b"\n# revise the explanation\n")
    commented = build(str(program))
    assert commented.source != initial.source and commented.recipe_id != initial.recipe_id
    assert commented.output_id == initial.output_id
    original_colour, original_metal, original_rough = ROLE_LOOK["wood"]
    changes = [
        ((.1, .2, .3, 1), original_metal, original_rough),
        (original_colour, .5, original_rough),
        (original_colour, original_metal, .1),
    ]
    for material in changes:
        monkeypatch.setitem(ROLE_LOOK, "wood", material)
        modified = build(str(program))
        assert modified.source == commented.source and modified.output_id != commented.output_id
        loaded = read_bundle(modified.bundle)
        defs = [doc["materials"] for doc, _ in loaded.levels]
        assert output_id([prims for _, prims in loaded.levels], loaded.sidecar, defs) == modified.output_id


def test_declared_input_must_resolve_inside_program_directory(workspace):
    p = workspace / "programs/box.gw.py"
    source = p.read_bytes()
    p.write_bytes(b'# /// script\n# dependencies = []\n# [tool.greenware]\n'
                  b'# inputs = ["../outside.txt"]\n# ///\n' + source)
    with pytest.raises(GreenwareError) as failure:
        build(str(p))
    assert failure.value.code == "BAD_RECIPE"


def test_runtime_metadata_can_change_without_changing_portable_fingerprint(workspace, monkeypatch):
    p = workspace / "programs/box.gw.py"
    local = build(str(p))
    version = recipe_module.metadata.version
    monkeypatch.setattr(recipe_module.metadata, "version", lambda name: "9.8.7" if name == "numpy" else version(name))
    other = build(str(p))
    assert local.recipe_id != other.recipe_id and local.bundle_generation != other.bundle_generation
    assert local.source == other.source and local.output_id == other.output_id
    assert local.fingerprint == other.fingerprint


def test_helper_modified_after_import_cannot_label_output_as_the_new_revision(tmp_path):
    program = tmp_path / "prop.gw.py"
    program.write_text(
        "from greenware import Asset, box\nimport dimensions\nfrom pathlib import Path\n"
        "def build(p):\n    a = Asset('prop')\n"
        "    a.part(box(dimensions.WIDTH, .2, .1), group='base', material='wood')\n"
        "    Path('dimensions.py').write_text('WIDTH = .90')\n    return a\n", encoding="utf-8",
    )
    (tmp_path / "dimensions.py").write_text("WIDTH = .25", encoding="utf-8")
    out = tmp_path / "out"
    with pytest.raises(GreenwareError) as failure:
        build(str(program), out=str(out))
    assert failure.value.code == "SOURCE_CHANGED"
    assert not out.exists()
