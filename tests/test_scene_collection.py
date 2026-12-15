"""A reviewed assembly includes the exact versions of all placed assets, even variants of one program."""
import hashlib
import json
from pathlib import Path

import pytest

from greenware.bundle.read import read_bundle
from helpers.three_ways import sdk
from test_save import cli, tree

ENTRY = "programs/square.scene.gw.py"
NAME = "square"
SCENE = """from greenware import Scene
PARAMS = {"space": 3, "private": "private-layout-note"}

def build(p):
    scene = Scene("square")
    rack = scene.asset("racks/seat.gw.py")
    scene.environment(fog_distance=22.)
    scene.place(rack, key="first", params={"size": .55})
    scene.place(rack, key="second", at=(p.space, 0, 0), params={"size": .9})
    scene.place(rack, key="last", at=(p.space*2, 0, 0), params={"size": .55})
    return scene
"""
SEAT = """from greenware import Asset, box
PARAMS = {"size": .55, "private": "private-asset-note"}

def build(p):
    seat = Asset("seat")
    seat.material("ash", base_color="#a46746")
    seat.part(box(p.size, .45, .4), group="top", material="ash", at=(0, 0, .2))
    return seat
"""


@pytest.fixture
def courtyard(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path(".greenware").mkdir()
    Path(".greenware/workspace.json").write_text('{"greenware":"workspace-1","name":"small"}')
    Path("programs/racks").mkdir(parents=True)
    Path("programs/racks/seat.gw.py").write_text(SEAT)
    Path(ENTRY).write_text(SCENE)
    built = sdk("build", program=ENTRY)
    assert "error" not in built, built
    return built


def saved(a):
    result = sdk("save", bundle=a["bundle"], generation=a["bundle_generation"], authors=["Studio"],
                 licence="CC0-1.0", harness="house", note="Checked spacing")
    assert "error" not in result, result
    return result


def revise(a):
    result = sdk("edit", program=ENTRY, base=a["source"], replacements=[{"old": "p.space*2", "new": "p.space*3"}])
    assert "error" not in result, result
    return result


def test_collection_keeps_only_reviewed_members_and_rebuilds_the_whole_scene_byte_for_byte(courtyard):
    a = courtyard
    original = Path(a["bundle"])
    before = tree(original)
    (original / "notes.txt").write_text("keep")
    (original / "assets/seat/notes.txt").write_text("local")
    assert sdk("measure", bundle=str(original))["bundle_generation"] == a["bundle_generation"]
    first = saved(a)
    assert first["output_id"] == hashlib.sha256(before["square.scene.glb"]).hexdigest()
    assert saved(a)["revision"] == first["revision"]
    b = revise(a)
    assert saved(b)["revision"] != first["revision"]
    assert sdk("save", bundle=a["bundle"], generation=a["bundle_generation"])["error"]["code"] == "REVIEW_CHANGED"
    result = cli("fetch", revision=first["revision"], out="back")
    assert result["source"] == a["source"] and tree("back") == before
    restored = sdk("build", program="back/square.scene.gw.py", out="again", trust=True)
    assert "error" not in restored, restored
    assert tree(restored["bundle"]) == before
    assert sdk("check", bundle="back", trust=True)["ok"]


def test_scene_export_follows_the_chain_and_preserves_source_free_nested_lineage(courtyard):
    a, b = courtyard, revise(courtyard)
    rows = sdk("source", program=b["bundle"], history=True)["history"]
    assert [r["source"] for r in rows] == [a["source"], b["source"]]
    assert rows[-1]["parent"] == rows[0]["source"]
    review = saved(b)
    delivered = cli("export", revision=review["revision"], out="portable", history=True)
    assert delivered["history_sources"] == [a["source"]]
    assert sdk("check", bundle="portable", trust=True)["ok"]
    ledger = sdk("source", program="portable/square.scene.gw.py", history=True)["history"]
    assert ledger[-1]["authors"] == ["Studio"]
    previous = Path("portable/history") / a["source"]
    assert (previous / "racks/seat.gw.py").is_file()
    assert sdk("build", program=str(previous / "square.scene.gw.py"), trust=True, out="old")["fingerprint"] == a["fingerprint"]
    again = sdk("export", bundle="portable", out="stripped")
    assert "error" not in again and not Path("stripped/history").exists()
    assert sdk("check", bundle="stripped", trust=True)["ok"]
    game = sdk("export", bundle="portable", out="game", runtime=True)
    assert "error" not in game, game
    assert game["fingerprint"] == b["fingerprint"] and game["output_id"] == delivered["output_id"]
    data = tree("game")
    assert all(f.endswith((".glb", ".gw.json", ".files.json")) for f in data)
    assert not any(b"private-" in v or b".gw.py" in v or b"from greenware" in v for v in data.values())
    side = json.loads(data["square.scene.gw.json"])
    assert side["authors"] == ["Studio"] and side["licence"] == "CC0-1.0"
    assert [r["source"] for r in side["lineage"]] == [a["source"], b["source"]]
    assert len(side["assets"]) == 2 and side["environment"]["fog_distance"] == 22.
    for row in side["assets"]:
        child = read_bundle(Path("game") / row["bundle"], runtime=True)
        assert row["lineage"] == child.sidecar["lineage"]
        assert child.sidecar["source"] == row["source"] == row["lineage"][-1]["source"]
        assert row["fingerprint"] == child.sidecar["fingerprint"]
    assert sdk("check", bundle="game")["error"]["code"] == "RUNTIME_ONLY"
    (previous / "racks/seat.gw.py").write_text("changed")
    assert sdk("export", bundle="portable", out="bad", runtime=True)["error"]["code"] == "BAD_BUNDLE"
    assert not Path("bad").exists()


def test_scene_pin_detects_a_nested_inventory_change_without_touching_the_geometry(courtyard):
    a = courtyard
    path = Path(a["bundle"]) / "assets/seat.2/seat.files.json"
    path.write_bytes(path.read_bytes() + b" ")
    result = sdk("save", bundle=a["bundle"], generation=a["bundle_generation"])
    assert result["error"]["code"] == "REVIEW_CHANGED"


def test_changed_scene_inputs_and_damaged_saved_children_never_reach_the_destination(courtyard):
    a = courtyard
    result = saved(a)
    bad = Path(a["bundle"]) / "racks/seat.gw.py"
    bad.write_text(SEAT + "\n# edit")
    assert sdk("save", bundle=a["bundle"], generation=a["bundle_generation"])["error"]["code"] == "BAD_BUNDLE"
    key = result["revision"]
    item = Path(result["collection"]) / key[:2] / key / "square/assets/seat/seat.glb"
    item.write_bytes(b"broken")
    for op in ("fetch", "export"):
        assert sdk(op, revision=key, out="bad")["error"]["code"] == "BAD_BUNDLE"
        assert not Path("bad").exists()


def test_review_fetch_and_runtime_export_agree_in_all_three_routes(courtyard):
    import asyncio
    from fastmcp import Client
    from greenware.ops.mcp import server

    async def compare():
        args = dict(bundle=courtyard["bundle"], generation=courtyard["bundle_generation"], authors=["Team"])
        async with Client(server(collection=True)) as client:
            async def call(op, **kw):
                answer = await client.call_tool(op, kw)
                return json.loads(answer.content[0].text)

            review = await call("save", **args)
            assert review == cli("save", **args) == sdk("save", **args)
            for op, extra in (("fetch", {}), ("export", {"runtime": True})):
                kw = dict(revision=review["revision"], **extra)
                via_mcp = await call(op, out=op + "-mcp", **kw)
                for via in (sdk, cli):
                    output = op + "-" + via.__name__
                    assert via(op, out=output, **kw) == {**via_mcp, "bundle": output}
                    assert tree(output) == tree(via_mcp["bundle"])

    asyncio.run(compare())


def test_the_placement_keeps_an_assets_edit_chain_even_outside_the_workspace(courtyard, tmp_path_factory, monkeypatch):
    import shutil

    program = "programs/racks/seat.gw.py"
    base = sdk("build", program=program)
    revised = sdk("edit", program=program, base=base["source"],
                  replacements=[{"old": "#a46746", "new": "#9a3344"}])
    scene = sdk("build", program=ENTRY)
    copy = sdk("export", bundle=scene["bundle"], out="portable")
    assert "error" not in copy, copy
    fresh = tmp_path_factory.mktemp("another")
    shutil.copytree("portable", fresh / "portable")
    monkeypatch.chdir(fresh)
    Path(".greenware").mkdir()
    Path(".greenware/workspace.json").write_text('{"greenware":"workspace-1","name":"another"}')
    rebuilt = sdk("build", program="portable/square.scene.gw.py", out="again", trust=True)
    assert tree(rebuilt["bundle"]) == tree("portable")
    first, second = [line for line in SCENE.splitlines() if "scene.place" in line][:2]
    rearranged = sdk("edit", program="portable/square.scene.gw.py", base=rebuilt["source"],
                     replacements=[{"old": first + "\n" + second, "new": second + "\n" + first}], trust=True)
    assert "error" not in rearranged, rearranged
    game = sdk("export", bundle=rearranged["bundle"], out="play", runtime=True)
    assert "error" not in game, game
    other, row = json.loads(Path("play/square.scene.gw.json").read_text())["assets"]
    assert row["bundle"] == "assets/seat.2"
    assert [r["source"] for r in row["lineage"]] == [base["source"], revised["source"]]
    assert len(other["lineage"]) == 1 and other["source"] != revised["source"]


def test_two_files_of_one_asset_with_a_lock_only_beside_the_second(courtyard):
    Path("programs/seat.gw.py").write_text(SEAT)
    Path("programs/seat.gw.py.lock").write_text("local lock")
    Path(ENTRY).write_text(SCENE.replace("    return scene",
                           '    scene.place(scene.asset("seat.gw.py"), at=(-3, 0, 0))\n    return scene'))
    twins = sdk("build", program=ENTRY)
    assert len(twins["assets"]) == 2
    assert saved(twins)["source"] == twins["source"]
    assert sdk("check", bundle=twins["bundle"])["ok"]


def test_a_portable_copy_refuses_an_edited_or_extra_prior_member_before_delivery(courtyard):
    b = revise(courtyard)
    path = Path("portable/square.scene.files.json")
    sdk("export", bundle=b["bundle"], out="portable", history=True)
    index = json.loads(path.read_bytes())
    index["previous"]["files"]["unexpected.txt"] = hashlib.sha256(b"unexpected").hexdigest()
    Path("portable/unexpected.txt").write_text("unexpected")
    path.write_text(json.dumps(index))
    assert sdk("export", bundle="portable", out="bad")["error"]["code"] == "BAD_BUNDLE"
    assert not Path("bad").exists()


def test_check_refuses_an_older_ledger_before_running_the_wrong_revision(courtyard):
    path = Path(courtyard["bundle"]) / "square.scene.files.json"
    old = json.loads(path.read_bytes())["history"]
    b = revise(courtyard)
    path.write_text(json.dumps({**json.loads(path.read_bytes()), "history": old}))
    assert sdk("check", bundle=b["bundle"])["error"]["code"] == "BAD_BUNDLE"


def test_no_earlier_child_programs_are_forwarded_without_asking(courtyard):
    import shutil

    program = "programs/racks/seat.gw.py"
    base = sdk("build", program=program)
    revised = sdk("edit", program=program, base=base["source"],
                  replacements=[{"old": "#a46746", "new": "#726864"}])
    scene = sdk("build", program=ENTRY)
    original = Path(scene["bundle"])
    child = original / "assets/seat"
    shutil.move(str(child), "scratch-seat")
    prior = sdk("export", bundle=revised["bundle"], out=str(child), history=True)
    assert prior["history_sources"] == [base["source"]]
    pin = sdk("measure", bundle=str(original))["bundle_generation"]
    review = sdk("save", bundle=str(original), generation=pin)
    assert sdk("fetch", revision=review["revision"], out="exact")["source"] == scene["source"]
    assert tree("exact") == tree(original)
    for path, flag in [("plain", False), ("all", True)]:
        answer = sdk("export", bundle="exact", history=flag, out=path)
        assert "error" not in answer, answer
        copy = Path(path) / "assets/seat"
        assert (copy / "history" / base["source"] / "seat.gw.py").exists() == flag
        assert len(read_bundle(copy).history) == 2
