"""M0-09: the fingerprint and source id, and `check` reports what moved."""
from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from engines.common import keep
from greenware.bundle.ids import fingerprint, source_id
from greenware.bundle.read import parse_glb, read_bundle
from helpers.three_ways import cli_args, sdk, three_ways

BOX = "programs/box.gw.py"


def _levels(bundle):
    return [prims for _, prims in bundle.levels]


def _box(workspace):
    built = sdk("build", program=BOX)
    return built, read_bundle(workspace / built["bundle"])


# The fingerprint


def test_same_program_same_fingerprint_in_fresh_processes(workspace):
    prints = set()
    for seed in ("1", "2"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        proc = subprocess.run(cli_args("build", program=BOX, out=f"out{seed}"), capture_output=True, text=True,
                              env=env, check=True)
        prints.add(json.loads(proc.stdout.splitlines()[-1])["fingerprint"])
    assert len(prints) == 1


def test_the_recorded_fingerprint_is_the_files(workspace):
    built, b = _box(workspace)
    assert fingerprint(_levels(b), b.sidecar) == b.sidecar["fingerprint"] == built["fingerprint"]


@pytest.mark.parametrize("field", ["positions", "normals", "uv0"])
def test_values_are_rounded_before_hashing(workspace, field):
    _, b = _box(workspace)
    base = fingerprint(_levels(b), b.sidecar)

    def nudged(by: float) -> str:
        levels = _levels(read_bundle(b.path))
        getattr(levels[0][0], field)[5] += by
        return fingerprint(levels, b.sidecar)

    assert nudged(3e-6) == base  # under the grid: positions 0.1 mm, the rest 1e-4
    assert nudged(2e-4) != base


def test_the_index_order_counts(workspace):
    _, b = _box(workspace)
    base = fingerprint(_levels(b), b.sidecar)
    levels = _levels(read_bundle(b.path))
    levels[0][0].indices[[0, 1]] = levels[0][0].indices[[1, 0]]
    assert fingerprint(levels, b.sidecar) != base


def test_the_sidecar_counts_in_canonical_form(workspace):
    _, b = _box(workspace)
    base = fingerprint(_levels(b), b.sidecar)
    side = dict(reversed(list(b.sidecar.items())))  # the same fields in another order
    side["fingerprint"] = "anything"  # the sidecar's own fingerprint field is left out
    assert fingerprint(_levels(b), side) == base
    side["licence"] = "CC0-1.0"
    assert fingerprint(_levels(b), side) != base


# The source id


def test_source_id_follows_text_and_parameters():
    text = 'PARAMS = {"a": 1}\n'
    base = source_id(text, {"a": 1})
    assert source_id(text.replace("\n", "\r\n"), {"a": 1}) == base
    assert source_id("﻿" + text, {"a": 1}) == base
    assert source_id(text, {"a": 2}) != base
    assert source_id(text + "# a note\n", {"a": 1}) != base
    assert source_id(text, {"b": 1, "a": 1}) == source_id(text, {"a": 1, "b": 1})


def test_line_endings_change_nothing_built(workspace):
    first = sdk("build", program=BOX)
    crlf = workspace / "crlf" / "box.gw.py"
    crlf.parent.mkdir()
    crlf.write_bytes((workspace / BOX).read_bytes().replace(b"\n", b"\r\n"))
    second = sdk("build", program="crlf/box.gw.py", out="out2")
    assert (first["source"], first["fingerprint"]) == (second["source"], second["fingerprint"])


# check


def test_check_passes_on_a_fresh_bundle(workspace):
    built, _ = _box(workspace)
    r = three_ways("check", bundle=built["bundle"])
    assert r["ok"] and r["moved"] == [] and r["sidecar"] == [] and r["links"] == []
    assert r["recorded"] == r["files"] == r["rebuilt"] == built["fingerprint"]
    assert r["source_recorded"] == r["source_rebuilt"] == built["source"]
    assert r["program"] == "out/box/box.gw.py"  # the bundle's own copy, with the recorded parameters
    keep("M0-09", {"box.check-passes.json": r})


def _move_vertex(glb: Path, vertex: int, dx: float) -> None:
    data = bytearray(glb.read_bytes())
    doc, _ = parse_glb(bytes(data))
    acc = doc["accessors"][doc["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
    view = doc["bufferViews"][acc["bufferView"]]
    json_len = struct.unpack_from("<I", data, 12)[0]
    at = 12 + 8 + json_len + 8 + view.get("byteOffset", 0) + acc.get("byteOffset", 0) + 12 * vertex
    (x,) = struct.unpack_from("<f", data, at)
    struct.pack_into("<f", data, at, x + dx)
    glb.write_bytes(bytes(data))


def test_check_finds_a_vertex_moved_in_the_files(workspace):
    built, _ = _box(workspace)
    _move_vertex(workspace / built["bundle"] / "box.glb", vertex=5, dx=0.001)
    r = three_ways("check", bundle=built["bundle"])
    assert not r["ok"] and r["recorded"] == r["rebuilt"] != r["files"]
    (m,) = r["moved"]
    assert m["largest"] == pytest.approx(0.001, abs=1e-6)
    assert {k: v for k, v in m.items() if k != "largest"} == {
        "level": 0, "material": "wood", "value": "position", "moved": 1, "of": 24, "first": 5, "parts": [0],
        "detail": ""}
    assert r["groups"] == {"0": "body"} and r["sidecar"] == [] and r["links"] == []
    keep("M0-09", {"box.check-moved-vertex.json": r})


def test_check_reports_what_a_parameter_moves(workspace):
    built, _ = _box(workspace)
    r = three_ways("check", bundle=built["bundle"], params={"width": 0.4004})
    assert not r["ok"] and r["files"] == r["recorded"] != r["rebuilt"]
    (m,) = r["moved"]  # every vertex sits at plus or minus half the width; nothing else moves
    assert (m["value"], m["moved"], m["of"]) == ("position", 24, 24)
    assert m["largest"] == pytest.approx(0.0002, abs=1e-6)
    assert [s["field"] for s in r["sidecar"]] == ["source"]
    keep("M0-09", {"box.check-width.json": r})


def test_under_the_grid_nothing_moves(workspace):
    built, _ = _box(workspace)
    r = sdk("check", bundle=built["bundle"], params={"width": 0.40002})  # 0.01 mm a side
    assert r["moved"] == []
    assert [s["field"] for s in r["sidecar"]] == ["source"]  # the parameters are part of the source id
    assert not r["ok"]


def test_check_rebuilds_an_edited_program(workspace):
    built, _ = _box(workspace)
    prog = workspace / BOX
    prog.write_text(prog.read_text(encoding="utf-8").replace("p.height / 2)", "p.height / 2 + 0.001)"),
                    encoding="utf-8")
    r = three_ways("check", bundle=built["bundle"], program=BOX)
    (m,) = r["moved"]
    assert (m["value"], m["moved"], m["parts"]) == ("position", 24, [0])
    assert m["largest"] == pytest.approx(0.001, abs=1e-6)
    assert sdk("check", bundle=built["bundle"])["ok"]  # the bundle's own copy is unchanged


def test_check_without_a_bundle(workspace):
    assert three_ways("check", bundle="out/none")["error"]["code"] == "NO_BUNDLE"


def test_the_cli_says_it_plainly(workspace):
    built, _ = _box(workspace)
    run = [sys.executable, "-m", "greenware", "check", "--bundle", built["bundle"]]
    good = subprocess.run(run, capture_output=True, text=True)
    assert good.returncode == 0 and "check passed" in good.stdout
    bad = subprocess.run(run + ["--params", '{"width": 0.4004}'], capture_output=True, text=True)
    assert bad.returncode == 2
    assert "check failed" in bad.stdout and "level 0  wood  position: 24 of 24 vertices, largest 0.2 mm" in bad.stdout
    keep("M0-09", {"box.check-width.txt": _text(bad.stdout)})


def _text(s: str) -> Path:
    p = Path("check-width.txt")
    p.write_text(s, encoding="utf-8")
    return p


def test_exact_change_below_the_rounding_grid_fails_all_three_ways(workspace):
    built, _ = _box(workspace)
    _move_vertex(workspace / built["bundle"] / "box.glb", vertex=5, dx=0.000002)
    report = three_ways("check", bundle=built["bundle"])
    assert not report["ok"] and report["integrity"] == "changed"
    assert report["changed_files"] == ["box.glb"] and report["moved"] == []
    assert report["output_files"] == report["output_recorded"] == report["output_rebuilt"]


def test_pbr_only_drift_is_read_from_the_delivered_glb(workspace):
    built, _ = _box(workspace)
    glb = workspace / built["bundle"] / "box.glb"
    data = glb.read_bytes()
    assert data.count(b'"metallicFactor":0.0') == 1
    glb.write_bytes(data.replace(b'"metallicFactor":0.0', b'"metallicFactor":0.8'))
    report = three_ways("check", bundle=built["bundle"])
    assert not report["ok"] and report["changed_files"] == ["box.glb"]
    assert report["output_recorded"] == report["output_rebuilt"] != report["output_files"]
    assert report["recipe_recorded"] == report["recipe_rebuilt"] and report["moved"] == []
    (change,) = report["materials"]
    assert (change["level"], change["material"]) == (0, "wood")
    assert change["bundle"]["pbrMetallicRoughness"]["metallicFactor"] == 0.8
    assert change["rebuilt"]["pbrMetallicRoughness"]["metallicFactor"] == 0.0


def test_known_source_corruption_refused_before_any_build(workspace, monkeypatch):
    built, _ = _box(workspace)
    source = workspace / built["bundle"] / "box.gw.py"
    source.write_bytes(source.read_bytes() + b"\n# an unrelated edit\n")
    from greenware.ops import build as operation_module

    monkeypatch.setattr(operation_module, "build_bundle", lambda *args, **kwargs: pytest.fail("program executed"))
    assert three_ways("check", bundle=built["bundle"])["error"]["code"] == "BAD_BUNDLE"


def test_recipe_drift_is_separate_from_geometry(workspace, monkeypatch):
    from greenware.run.recipe import metadata

    built, _ = _box(workspace)
    version = metadata.version
    monkeypatch.setattr(metadata, "version", lambda n: "0.1" if n == "numpy" else version(n))
    report = sdk("check", bundle=built["bundle"])
    assert report["ok"] and report["integrity"] == "match" and report["moved"] == []
    assert report["recipe_recorded"] != report["recipe_rebuilt"]
    assert report["output_recorded"] == report["output_files"] == report["output_rebuilt"]
    strict = sdk("check", bundle=built["bundle"], require_same_recipe=True)
    assert not strict["ok"] and strict["integrity"] == "match" and strict["moved"] == []
    assert strict["recipe_recorded"] != strict["recipe_rebuilt"]


def test_require_same_recipe_through_public_interfaces(workspace):
    built, _ = _box(workspace)
    report = three_ways("check", bundle=built["bundle"], require_same_recipe=True)
    assert report["ok"] and report["recipe_recorded"] == report["recipe_rebuilt"]


def test_check_refuses_a_bundle_with_no_file_inventory(workspace):
    import hashlib
    from greenware.bundle.glb import write_glb

    built, generated = _box(workspace)
    folder = workspace / "legacy"
    folder.mkdir()
    old = {k: v for k, v in generated.sidecar.items() if k not in {"files", "recipe", "output_id"}}
    old["fingerprint"] = fingerprint(_levels(generated), old)
    raw = json.dumps(old).encode("utf-8")
    (folder / "box.gw.json").write_bytes(raw)
    extras = {"greenware": {"sidecar": "box.gw.json", "sha256": hashlib.sha256(raw).hexdigest()}}
    (folder / "box.glb").write_bytes(write_glb("box", _levels(generated)[0], extras))
    for filename in ("box.gw.py", "box.parts.json"):
        (folder / filename).write_bytes((workspace / built["bundle"] / filename).read_bytes())
    assert sdk("check", bundle=str(folder))["error"]["code"] == "BAD_BUNDLE"
