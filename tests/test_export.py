"""A full author copy and a source-free runtime copy have different consumers."""
import json
from pathlib import Path
import shutil

import pytest

from conftest import validate_glbs
from greenware.bundle.read import parse_glb, read_bundle
from greenware.ops.mcp import server
from helpers.three_ways import sdk
from test_save import cli, tree

PROGRAM = "programs/box.gw.py"


def reviewed(workspace):
    root = workspace / ".greenware"
    root.mkdir(exist_ok=True)
    (root / "workspace.json").write_text('{"greenware":"workspace-1","name":"test"}')
    program = Path(PROGRAM)
    program.write_text(program.read_text() + "\n# local-workshop-only-marker\n")
    a = sdk("build", program=PROGRAM)
    b = sdk("edit", program=PROGRAM, base=a["source"], replacements=[{"old": '"width": 0.4', "new": '"width": 0.7'}])
    return a, b


def test_full_copy_and_history_rebuild_without_changing_the_original(workspace):
    a, b = reviewed(workspace)
    before = tree(b["bundle"])
    full = sdk("export", bundle=b["bundle"], out="copy")
    assert full["bundle_generation"] == b["bundle_generation"]
    assert tree("copy") == before and sdk("check", bundle="copy")["ok"]
    sent = cli("export", bundle=b["bundle"], out="delivery", history=True)
    assert sent["history_sources"] == [a["source"]]
    assert sdk("check", bundle="delivery")["ok"]
    assert tree(b["bundle"]) == before
    prior = Path("delivery/history") / a["source"]
    assert (prior / "box.gw.py").is_file()
    assert sdk("build", program=str(prior / "box.gw.py"), out="prior", trust=True)["fingerprint"] == a["fingerprint"]
    (prior / "box.gw.py").write_text("damaged")
    assert sdk("check", bundle="delivery")["error"]["code"] == "BAD_BUNDLE"


def test_forwarding_a_portable_history_requires_explicit_opt_in_and_verifies_its_inputs(workspace):
    import hashlib

    first, second = reviewed(workspace)
    with_history = sdk("export", bundle=second["bundle"], out="between", history=True)
    assert with_history["history_sources"] == [first["source"]]
    shutil.move(".greenware", "removed")
    simple = sdk("export", bundle="between", out="default")
    assert simple["history_sources"] == [] and tree("default") == tree(second["bundle"])
    portable = sdk("export", bundle="between", out="portable", history=True)
    assert portable["history_sources"] == [first["source"]] and tree("between") == tree("portable")

    name = "history/" + first["source"] + "/revision.json"
    meta, inventory = Path("portable", name), Path("portable/box.files.json")
    doc = json.loads(meta.read_bytes())
    doc["params"]["width"] = 19
    meta.write_text(json.dumps(doc))
    index = json.loads(inventory.read_bytes())
    index["files"][name] = hashlib.sha256(meta.read_bytes()).hexdigest()
    inventory.write_text(json.dumps(index))
    assert sdk("export", bundle="portable", out="bad", history=True)["error"]["code"] == "BAD_BUNDLE"
    assert not Path("bad").exists()


def test_runtime_copy_keeps_reviewed_identity_and_never_the_source(workspace):
    a, b = reviewed(workspace)
    saved = sdk("save", bundle=b["bundle"], generation=b["bundle_generation"], authors=["Workshop"],
                licence="CC-BY-4.0", model="author", note="local-workshop-only-marker")
    result = sdk("export", revision=saved["revision"], out="game", runtime=True)
    assert result["fingerprint"] == b["fingerprint"] and result["output_id"] == b["output_id"]
    assert set(tree("game")) == {"box.glb", "box.gw.json", "box.files.json"}
    assert all(b"local-workshop-only-marker" not in raw for raw in tree("game").values())
    game = read_bundle("game", runtime=True)
    assert game.sidecar["licence"] == "CC-BY-4.0" and game.sidecar["authors"] == ["Workshop"]
    assert game.sidecar["source"] == b["source"] and game.sidecar["fingerprint"] == b["fingerprint"]
    assert game.sidecar["lineage"][0]["source"] == a["source"]
    assert game.sidecar["lineage"][0]["fingerprint"] == a["fingerprint"]
    assert game.sidecar["lineage"][-1]["source"] == b["source"]
    assert "recipe" not in game.sidecar and "parameters" not in game.sidecar
    assert sdk("check", bundle="game")["error"]["code"] == "RUNTIME_ONLY"
    assert sdk("measure", bundle="game")["error"]["code"] == "RUNTIME_ONLY"
    original = (Path(b["bundle"]) / "box.glb").read_bytes()
    raw = Path("game/box.glb").read_bytes()
    assert parse_glb(raw)[1] == parse_glb(original)[1]
    report, = validate_glbs([workspace / "game/box.glb"])
    assert not report["errors"] and not report["warnings"]
    assert read_bundle(b["bundle"]).generation == b["bundle_generation"]


def test_an_export_refuses_a_conflict_before_writing(workspace):
    a, b = reviewed(workspace)
    for path in ("empty", "mine"):
        Path(path).mkdir()
    Path("mine/notes").write_text("project")
    for path in ("empty", "mine"):
        assert sdk("export", bundle=b["bundle"], out=path)["error"]["code"] == "DESTINATION_EXISTS"
    assert tree("mine") == {"notes": b"project"} and not tree("empty")
    for options in ({"history": True, "runtime": True}, {"revision": "invalid"}):
        assert sdk("export", out="none", bundle=b["bundle"], **options)["error"]["code"] == "BAD_ARGUMENT"
    assert not Path("none").exists()
    shutil.move(".greenware", "removed")
    failed = sdk("export", bundle=b["bundle"], history=True, out="incomplete")
    assert failed["error"]["code"] == "HISTORY_UNAVAILABLE"
    assert not Path("incomplete").exists()


def test_opting_in_to_collection_tools_supports_runtime_export(workspace):
    import asyncio
    from fastmcp import Client

    _, built = reviewed(workspace)

    async def send():
        async with Client(server(collection=True)) as client:
            reply = await client.call_tool("export", {"bundle": built["bundle"], "out": "via-mcp", "runtime": True})
            return json.loads(reply.content[0].text)

    answer = asyncio.run(send())
    from_cli = cli("export", bundle=built["bundle"], runtime=True, out="via-cli")
    from_sdk = sdk("export", bundle=built["bundle"], runtime=True, out="via-sdk")
    assert answer == {**from_cli, "bundle": "via-mcp"} == {**from_sdk, "bundle": "via-mcp"}
    assert tree("via-mcp") == tree("via-sdk") == tree("via-cli")


@pytest.mark.parametrize("name", ["bracket", "character"])
def test_each_runtime_level_preserves_skin_nodes_materials_and_binary(workspace, name):
    built = sdk("build", program=f"programs/{name}.gw.py")
    result = sdk("export", bundle=built["bundle"], out="delivered", runtime=True)
    assert "error" not in result, result
    paths = sorted(Path("delivered").glob("*.glb"))
    assert len(paths) == len(built["levels"])
    for path in paths:
        before, source = parse_glb((Path(built["bundle"]) / path.name).read_bytes())
        after, dest = parse_glb(path.read_bytes())
        assert source == dest
        for k in ("materials", "nodes", "meshes", "skins", "animations"):
            assert before.get(k) == after.get(k)
    assert all(not r["errors"] for r in validate_glbs([path.resolve() for path in paths]))


def test_runtime_material_roles_do_not_get_replaced_by_group_slot_names(workspace):
    from test_group_slots import BRIDGE

    Path("footbridge.gw.py").write_text(BRIDGE)
    original = sdk("build", program="footbridge.gw.py", merge="group")
    result = sdk("export", bundle=original["bundle"], out="game", runtime=True)
    assert "error" not in result, result
    for file in Path("game").glob("*.glb"):
        doc, binary = parse_glb(file.read_bytes())
        full, before = parse_glb((Path(original["bundle"]) / file.name).read_bytes())
        assert doc["materials"] == full["materials"] and binary == before
    assert read_bundle("game", runtime=True).sidecar["output_id"] == original["output_id"]


def test_portable_history_can_replay_the_actual_grouped_parent(workspace):
    from test_group_slots import BRIDGE
    from test_source_edit import _mark

    _mark(workspace)
    name = "footbridge.gw.py"
    Path(name).write_text(BRIDGE)
    plain = sdk("build", program=name, out="material")
    grouped = sdk("build", program=name, merge="group")
    assert plain["source"] == grouped["source"] and plain["fingerprint"] != grouped["fingerprint"]
    updated = sdk("edit", program=name, base=grouped["source"], replacements=[{"old": ".68", "new": ".69"}])
    result = sdk("export", bundle=updated["bundle"], out="sent", history=True)
    assert "error" not in result, result
    path = Path("sent/history", grouped["source"])
    revision = json.loads((path / "revision.json").read_bytes())
    recovered = sdk("build", program=str(path / revision["entry"]), merge=revision["merge"],
                    params=revision["params"], out="recovered", trust=True)
    assert recovered["fingerprint"] == revision["fingerprint"] == grouped["fingerprint"]


def test_losing_the_history_header_never_forwards_private_earlier_programs(workspace):
    first, second = reviewed(workspace)
    assert sdk("export", bundle=second["bundle"], out="lost", history=True)["history_sources"] == [first["source"]]
    index = Path("lost/box.files.json")
    content = json.loads(index.read_bytes())
    del content["history"], content["history_sources"], content["files"]["box.history.json"]
    index.write_text(json.dumps(content))
    Path("lost/box.history.json").unlink()
    assert sdk("export", bundle="lost", out="unwanted")["error"]["code"] == "BAD_BUNDLE"
    assert not Path("unwanted").exists()


def test_mixed_family_parameters_and_workshop_text_stay_in_the_author_copy(workspace):
    Path("kit.py").write_text(
        'from greenware import declare\n'
        'SHOP = declare.family("shop", width=declare.number(.25, .1, .5))\n')
    Path("fixture.gw.py").write_text(
        'from greenware import Asset, box\nfrom kit import SHOP\n'
        'PARAMS = {**SHOP, "note": "workshop-only-string"}\n'
        'def build(p):\n'
        '    a = Asset("fixture")\n'
        '    a.part(box(p.width, .1, .1), material="wood", group="base")\n'
        '    return a\n')
    built = sdk("build", program="fixture.gw.py")
    assert "error" not in built, built
    author = read_bundle(built["bundle"])
    assert author.sidecar["families"]["shop"] and author.sidecar["params"]["note"]["value"] == "workshop-only-string"
    game = sdk("export", bundle=built["bundle"], out="private", runtime=True)
    assert "error" not in game, game
    assert all(b"workshop-only-string" not in raw for raw in tree("private").values())
    assert not {"params", "families"} & set(read_bundle("private", runtime=True).sidecar)
    assert parse_glb(Path("private/fixture.glb").read_bytes())[1] == parse_glb(
        (author.path / "fixture.glb").read_bytes())[1]


def test_runtime_lineage_identifies_every_parent_with_its_original_credit():
    from greenware.bundle.history import parents, root
    from greenware.bundle.runtime import verified
    from greenware.errors import GreenwareError

    chain = [root({"source": s * 64, "fingerprint": f * 64, "authors": [name], "asset": name},
                  parent=prev * 64 if prev else None)
             for s, f, name, prev in (("a", "1", "one", ""), ("b", "2", "two", "a"), ("c", "3", "three", "b"))]
    lineage = [{k: v for k, v in item.items() if k not in ("date", "note", "model")} for item in chain]
    side = {**lineage[-1], "runtime": "runtime-1", "lineage": lineage, "remixed_from": parents(chain)}
    assert verified(side, {}, set(), allowed=True) == chain
    one, two = parents(chain)
    for wrong in ([], [two], [two, one], [one, {**two, "authors": []}], [one, {**two, "source": "e" * 64}]):
        with pytest.raises(GreenwareError, match="parents"):
            verified({**side, "remixed_from": wrong}, {}, set(), allowed=True)
