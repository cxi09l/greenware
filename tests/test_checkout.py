"""A handoff can continue under its original name without executing past revisions."""
from pathlib import Path

import greenware
from greenware.ops.table import load_all
from helpers.three_ways import sdk
from test_export import reviewed
from test_remix import good
from test_save import cli, tree
from test_scene_collection import courtyard


def receive(last, monkeypatch, *, history=True):
    copy = good("export", bundle=last["bundle"], out="reader/inbox", history=history)
    monkeypatch.chdir("reader")
    Path(".greenware").mkdir()
    Path(".greenware/workspace.json").write_text('{"greenware":"workspace-1","name":"reader"}')
    return good("save", bundle="inbox", generation=copy["bundle_generation"], authors=["Moss"],
                licence="CC0-1.0", note="Approved local copy")


def test_checkout_is_manual_and_never_in_the_collection_server():
    commands = load_all(collection=True)
    assert not commands["checkout"].mcp
    assert "checkout" not in load_all()
    assert "checkout" in good("discover", capabilities=True)["capabilities"]["collection"]["sdk_cli_only"]


def test_same_name_edit_then_forward_every_received_source_without_rebuilding_the_ancestors(workspace, monkeypatch):
    first, last = reviewed(workspace)
    saved = receive(last, monkeypatch)
    initial = tree(".")
    preview = good("checkout", revision=saved["revision"])
    assert cli("checkout", revision=saved["revision"]) == preview
    assert not preview["copied"] and preview["source"] == last["source"]
    assert preview["authors"] == ["Moss"] and preview["bundle_generation"] == saved["bundle_generation"]
    assert preview["history_sources"] == [first["source"]] and not preview["missing_sources"]
    assert "greenware" in preview["imports"] and preview["inputs"] == ["box.gw.py"]
    assert tree(".") == initial
    current = cli("checkout", revision=saved["revision"], trust=True)
    assert current == {**preview, "copied": True}
    assert Path(current["program"]) == Path("programs/box/box.gw.py")
    assert tree("programs/box") == {"box.gw.py": Path("inbox/box.gw.py").read_bytes()}
    assert not Path("out").exists()
    assert good("source", program=current["program"], params=True)["source"] == last["source"]
    new = good("edit", program=current["program"], base=current["source"], params=current["params"],
               merge=current["merge"], replacements=[dict(old='"width": 0.7', new='"width": 0.9')])
    assert new["source"] != current["source"] and new["asset"] == "box"
    delivered = good("export", bundle=new["bundle"], out="delivery", history=True)
    assert delivered["history_sources"] == [first["source"], last["source"]]
    assert tree("delivery/history/" + first["source"]) == tree("inbox/history/" + first["source"])
    chain = good("source", program="delivery", history=True)["history"]
    assert chain[-2]["authors"] == ["Moss"] and chain[-2]["licence"] == "CC0-1.0"
    assert chain[-1]["parent"] == last["source"]
    assert good("check", bundle="delivery", trust=True)["ok"]
    assert all(Path(name).read_bytes() == data for name, data in initial.items())


def test_checkout_preserves_scene_inputs_and_the_placed_assets_own_chain(courtyard, monkeypatch):
    from test_scene_collection import ENTRY

    seat = "programs/racks/seat.gw.py"
    old_seat = good("build", program=seat)
    new_seat = good("edit", program=seat, base=old_seat["source"],
                    replacements=[{"old": "#a46746", "new": "#27765c"}])
    start = good("build", program=ENTRY)
    active = good("edit", program=ENTRY, base=start["source"], params={"space": 4},
                  replacements=[{"old": "p.space*2", "new": "p.space*3"}])
    saved = receive(active, monkeypatch)
    current = good("checkout", revision=saved["revision"], trust=True)
    assert current["kind"] == "scene" and current["params"]["space"] == 4
    assert "racks/seat.gw.py" in current["inputs"] and not current["missing_sources"]
    assert Path("programs/square/racks/seat.gw.py").read_bytes() == Path("inbox/racks/seat.gw.py").read_bytes()
    assert (Path(".greenware/revisions") / new_seat["source"] / "history.json").is_file()
    new = good("edit", program=current["program"], base=current["source"], params=current["params"],
               replacements=[dict(old="p.space*3", new="p.space*4")])
    outgoing = good("export", bundle=new["bundle"], out="delivery", history=True)
    assert outgoing["history_sources"] == [courtyard["source"], start["source"], active["source"]]
    folder = Path("assets/seat/history") / old_seat["source"]
    assert tree("inbox" / folder) == tree("delivery" / folder) and tree("delivery" / folder)
    assert good("check", bundle="delivery", trust=True)["ok"]


def test_checkout_reports_an_absent_ancestor_and_never_replaces_work(workspace, monkeypatch):
    first, last = reviewed(workspace)
    saved = receive(last, monkeypatch, history=False)
    args = dict(revision=saved["revision"], trust=True)
    preview = greenware.checkout(revision=saved["revision"])
    assert preview.missing_sources == [first["source"]] and "--history" in preview.text()
    Path("programs/box").mkdir(parents=True)
    Path("programs/box/mine").write_bytes(b"game work")
    original = tree(".")
    assert sdk("checkout", **args)["error"]["code"] == "DESTINATION_EXISTS"
    assert tree(".") == original
    assert sdk("checkout", **args, out=".greenware/collection")["error"]["code"] == "BAD_ARGUMENT"


def test_checkout_refuses_different_credit_or_a_damaged_collection_before_writing(workspace, monkeypatch):
    first, last = reviewed(workspace)
    saved = receive(last, monkeypatch)
    args = dict(revision=saved["revision"], trust=True)
    other = good("save", bundle="inbox", generation=saved["bundle_generation"], authors=["Different"])
    good("checkout", **args)
    Path("programs/box").rename("reserved")
    original = tree(".")
    refused = sdk("checkout", revision=other["revision"], trust=True)
    assert refused["error"]["code"] == "REVISION_CONFLICT" and tree(".") == original
    key = saved["revision"]
    base = Path(saved["collection"]) / key[:2] / key / "box"
    (base / "history" / first["source"] / "box.gw.py").write_text("broken earlier program")
    original = tree(".")
    assert sdk("checkout", **args)["error"]["code"] == "BAD_BUNDLE"
    assert tree(".") == original


def test_checkout_respects_the_destinations_recovery_journal_before_installing_revisions(workspace, monkeypatch):
    from greenware.bundle.storage import _journal

    _, last = reviewed(workspace)
    saved = receive(last, monkeypatch)
    pending = _journal(Path("programs/box"))
    pending.mkdir(parents=True)
    (pending / "previous.json").write_text('{"schema":"publish-2","backup":[]}')
    before = tree(".")
    result = sdk("checkout", revision=saved["revision"], trust=True)
    assert result["error"]["code"] == "BUNDLE_RECOVERY_REQUIRED"
    assert tree(".") == before and not Path("programs/box").exists()


def test_checkout_never_repairs_a_saved_scene_or_placed_assets_journal(courtyard, monkeypatch):
    from greenware.bundle.storage import _journal

    saved = receive(courtyard, monkeypatch)
    key = saved["revision"]
    collection = Path(saved["collection"]) / key[:2] / key / "square"
    child = next((collection / "assets").glob("*/seat.gw.json")).parent
    pending = _journal(child)
    pending.mkdir()
    (pending / "previous.json").write_text('{"schema":"publish-2","backup":[]}')
    before = tree(".")
    for trust in (False, True):
        result = sdk("checkout", revision=key, trust=trust)
        assert result["error"]["code"] == "BUNDLE_RECOVERY_REQUIRED"
        assert tree(".") == before


def test_placed_variant_can_also_be_an_ancestor_of_the_other_variant(courtyard, monkeypatch):
    from test_scene_collection import ENTRY

    seat = "programs/racks/seat.gw.py"
    first = good("build", program=seat)
    next_one = good("edit", program=seat, base=first["source"],
                    replacements=[dict(old="#a46746", new="#27765c")])
    good("edit", program=seat, base=next_one["source"], params={"size": .9},
         replacements=[dict(old="#27765c", new="#a46746")])
    scene = good("build", program=ENTRY)
    saved = receive(scene, monkeypatch)
    current = good("checkout", revision=saved["revision"], trust=True)
    assert not current["missing_sources"]
    copy = good("build", program=current["program"], params=current["params"])
    assert copy["source"] == scene["source"]
    good("export", bundle=copy["bundle"], out="resend", history=True)
    old = next(Path("inbox/assets").glob("*/history/" + first["source"]))
    assert tree(old) and tree(old) == tree(Path("resend") / old.relative_to("inbox"))
    assert good("check", bundle="resend", trust=True)["ok"]


def test_checkout_of_a_remix_keeps_its_original_footer_and_group_slots_without_extending_trust(workspace, monkeypatch):
    from greenware.ops import trust
    from test_save import finished

    Path(".greenware").mkdir(exist_ok=True)
    Path(".greenware/workspace.json").write_text('{"greenware":"workspace-1","name":"desk"}')
    parent = greenware.save(**finished(.65))
    fork = greenware.remix(parent.revision, "courier", trust=True)
    prior = good("build", program=fork.program, params={"width": .35}, merge="group")
    saved = receive(prior, monkeypatch)
    monkeypatch.setattr(trust, "_built", set())
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(Path("not-built-here.txt").resolve()))
    copied = good("checkout", revision=saved["revision"], trust=True)
    assert not trust._built_here(prior["source"]) and not trust._built_here(parent.source)
    assert copied["merge"] == "group" and copied["params"]["width"] == .35
    record, = Path("inbox").glob("remix-*.json")
    files = tree("programs/courier")
    assert files == {f.name: f.read_bytes() for f in (record, Path("inbox/courier.gw.py"))}
    revised = good("edit", program=copied["program"], base=copied["source"],
                   merge=copied["merge"], params=copied["params"],
                   replacements=[dict(old="p.width", new="p.width * .8")])
    assert good("source", program=revised["bundle"], params=True)["merge"] == "group"
    result = good("export", bundle=revised["bundle"], out="next", history=True)
    assert result["history_sources"] == [parent.source, prior["source"]]
    chain = good("source", program="next", history=True)["history"]
    assert [v["asset"] for v in chain] == ["box", "courier", "courier"]
    assert chain[0]["authors"] == parent.authors
