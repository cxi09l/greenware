"""A remix carries the same credit when exploring a range or inspecting a refused edit."""
import hashlib
import json
from pathlib import Path

import greenware
import pytest

from greenware.bundle.read import read_bundle
from helpers.three_ways import sdk, three_ways
from test_save import tree


PLANK = """from greenware import Asset, box, declare
PARAMS = {"width": declare.number(1.0, 0.5, 1.5)}

def build(p):
    a = Asset("plank")
    a.part(box(p.width, .2, .1), group="base", material="wood", at=(0, 0, .05))
    a.targets(triangles={0: 11 if p.width > 1 else 12})
    return a
"""


def fork(workspace):
    Path(".greenware").mkdir(exist_ok=True)
    Path(".greenware/workspace.json").write_text('{"greenware":"workspace-1","name":"studio"}')
    Path("programs/plank.gw.py").write_text(PLANK)
    built = greenware.build("programs/plank.gw.py")
    parent = greenware.save(bundle=built.bundle, generation=built.bundle_generation, authors=["Rae"])
    child = sdk("remix", revision=parent.revision, name="pier", trust=True)
    return child["program"], parent.source


def inspect(path, source, *, failed):
    measured = three_ways("measure", bundle=path, level=0, contacts=True)
    assert "error" not in measured, measured
    assert measured["contacts"]["component_count"] == 1
    assert sdk("measure", bundle=path)["levels"][0]["triangles"] == 12
    preview = read_bundle(path, looking=True)
    assert preview.history[0]["source"] == source
    assert preview.history[-1]["source"] == preview.sidecar["source"]
    assert preview.sidecar["remixed_from"][0]["authors"] == ["Rae"]
    root = Path(path)
    files = json.loads((root / "pier.files.json").read_bytes())
    digest = hashlib.sha256((root / "pier.history.json").read_bytes()).hexdigest()
    assert digest == files["history"] == files["files"]["pier.history.json"]
    if failed:
        assert preview.sidecar["failed"][0]["target"] == "triangles"
        assert sdk("check", bundle=path)["error"]["code"] == "FAILED_BUNDLE"
    else:
        assert "failed" not in preview.sidecar
    return preview


def test_failed_remix_edit_keeps_the_selected_base_and_only_a_preview(workspace):
    program, source = fork(workspace)
    built = greenware.build(program, merge="group")
    before = tree(built.bundle), tree(".greenware/revisions"), Path(program).read_bytes()
    refused = three_ways("edit", program=program, base=built.source,
                         replacements=[{"old": "p.width > 1", "new": "p.width > .75"}])
    assert refused["error"]["code"] == "TARGET_FAILED"
    path = "out/pier.failed"
    assert path in refused["error"]["next"]
    preview = inspect(path, source, failed=True)
    assert [r["source"] for r in preview.history[:-1]] == [source, built.source]
    assert preview.history[-1]["merge"] == "group"
    assert three_ways("picture", bundle=path, clay=True, size=96)["clay"]
    assert (tree(built.bundle), tree(".greenware/revisions"), Path(program).read_bytes()) == before
    greenware.build(program)
    assert not Path(path, "pier.history.json").exists()


def test_remix_comparison_rows_can_be_inspected_with_credit_even_on_a_miss(workspace):
    program, source = fork(workspace)
    before = tree(".greenware/revisions")
    result = three_ways("build", program=program, extremes=3)
    assert not result["ok"] and len(result["builds"]) == 3
    assert [r.get("error", {}).get("code") for r in result["builds"]] == [None, None, "TARGET_FAILED"]
    for row in result["builds"]:
        preview = inspect(row["bundle"], source, failed="error" in row)
        assert preview.sidecar["params"]["width"]["value"] == (row["value"] or 1.)
    assert tree(".greenware/revisions") == before
    assert not Path("out/pier").exists()
    greenware.build(program, extremes=2)
    assert not Path(result["builds"][-1]["bundle"]).exists()
    path = result["builds"][0]["bundle"]
    Path(path, "pier.history.json").write_bytes(b"{}")
    assert sdk("measure", bundle=path)["error"]["code"] == "BAD_BUNDLE"


@pytest.mark.parametrize("moved", [False, True])
def test_lost_remix_footer_never_yields_an_uncredited_comparison(workspace, moved):
    program, _ = fork(workspace)
    if moved:
        folder = Path(program).parent.rename("programs/study")
        program = (folder / "pier.gw.py").as_posix()
    Path(program).write_text(PLANK.replace('Asset("plank")', 'Asset("pier")'))
    assert sdk("build", program=program)["error"]["code"] == "BAD_REMIX"
    result = sdk("build", program=program, extremes=2)
    assert not result["ok"] and len(result["builds"]) == 2
    for row in result["builds"]:
        assert row["error"]["code"] == "BAD_REMIX"
        assert not row["built"] and not row["bundle"]
    assert not list(Path(result["folder"]).rglob("*.glb"))
    # The original, now beside another asset's record, can still be built.
    original = Path(program).with_name("plank.gw.py")
    original.write_text(PLANK)
    assert greenware.build(original.as_posix(), extremes=2).ok
