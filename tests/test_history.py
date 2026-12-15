"""The bundle carries the branch an editor actually took. A date is not geometry."""
import hashlib
import json
from pathlib import Path
import shutil

import pytest

from greenware.bundle import history
from helpers.three_ways import sdk, three_ways

BOX = "programs/box.gw.py"


@pytest.fixture
def tracked(workspace):
    control = workspace / ".greenware"
    control.mkdir(exist_ok=True)
    (control / "workspace.json").write_text('{"greenware":"workspace-1","name":"t"}')
    return workspace


def build():
    row = sdk("build", program=BOX)
    assert "bundle" in row, row
    return row


def change(base, old, new):
    row = sdk("edit", program=BOX, base=base["source"], replacements=[{"old": old, "new": new}])
    assert "bundle" in row, row
    return row


def test_an_edit_after_returning_to_a_base_keeps_just_its_branch(tracked):
    a = build()
    b = change(a, '"width": 0.4', '"width": 0.5')
    text = Path(BOX).read_bytes()
    c = change(b, '"width": 0.5', '"width": 0.6')
    d = change(c, '"width": 0.6', '"width": 0.7')
    previous = [row["source"] for row in (a, b, c, d)]
    full = three_ways("source", program=d["bundle"], history=True)
    assert [row["source"] for row in full["history"]] == previous
    assert [row["parent"] for row in full["history"]] == [None, *previous[:-1]]
    assert [row["fingerprint"] for row in full["history"]] == [row["fingerprint"] for row in (a, b, c, d)]
    Path(BOX).write_bytes(text)
    branch = change(b, '"width": 0.5', '"width": 0.8')
    # Send the bundle alone, with no workspace folder or earlier texts.
    shutil.copytree(branch["bundle"], "portable")
    shutil.move(".greenware", "aside")
    found = three_ways("source", program="portable/box.gw.py", history=True)
    assert [r["source"] for r in found["history"]] == [a["source"], b["source"], branch["source"]]
    assert not Path("portable/history").exists()


def test_converging_branches_keep_the_current_path_through_rebuild_and_edit(tracked):
    a = build()
    text = Path(BOX).read_bytes()
    b = change(a, '"width": 0.4', '"width": 0.5')
    c = change(b, '"width": 0.5', '"width": 0.6')
    Path(BOX).write_bytes(text)
    d = change(a, '"width": 0.4', '"width": 0.7')
    same = change(d, '"width": 0.7', '"width": 0.6')
    assert same["source"] == c["source"] == build()["source"]
    e = change(same, '"width": 0.6', '"width": 0.8')
    trail = sdk("source", program=e["bundle"], history=True)["history"]
    assert [r["source"] for r in trail] == [r["source"] for r in (a, d, c, e)]


def test_edits_of_grouped_assets_inherit_the_actual_parent_fingerprint(tracked):
    from test_group_slots import BRIDGE

    name = "footbridge.gw.py"
    Path(name).write_text(BRIDGE)
    one = sdk("build", program=name, out="first")
    grouped = sdk("build", program=name, merge="group")
    assert one["fingerprint"] != grouped["fingerprint"]
    changed = sdk("edit", program=name, base=grouped["source"],
                  replacements=[{"old": ".68", "new": ".69"}])
    rows = sdk("source", program=changed["bundle"], history=True)["history"]
    assert rows[0]["fingerprint"] == grouped["fingerprint"]


def test_a_complete_or_short_report_counts_the_ledger_exactly_once(workspace):
    from greenware.measure.report import report_files

    files = ["box.gw.json", "box.gw.py", "box.files.json", "box.glb"]
    for whole in (True, False):
        expected = sorted([*files, "box.history.json"])
        for snapshot in (files, [*files, "box.history.json", "sheet.png", "values.png"]):
            history, shown, left = report_files("box", snapshot, whole)
            assert sorted(shown + ([history] if history else [])) == expected and left == 0
    many = files + [f"library/module_{i}.py" for i in range(300)]
    history, shown, left = report_files("box", many, False)
    assert not history and left > 0 and len(shown) + left == len(many) + 1


def test_unrelated_history_with_the_same_name_is_not_owned(workspace):
    path = Path("out/box/box.history.json")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"personal")
    assert sdk("build", program=BOX)["error"]["code"] == "BUNDLE_FILE_CONFLICT"
    assert path.read_bytes() == b"personal"


def test_first_build_on_another_day_has_same_geometry_and_output(workspace, monkeypatch):
    monkeypatch.setattr(history, "today", lambda: "2026-01-01")
    a = build()
    path = Path(a["bundle"]) / "box.history.json"
    raw = path.read_bytes()
    monkeypatch.setattr(history, "today", lambda: "2026-02-14")
    b = build()
    assert path.read_bytes() != raw and a["bundle_generation"] != b["bundle_generation"]
    assert all(a[k] == b[k] for k in ("fingerprint", "output_id", "source"))
    assert sdk("check", bundle=b["bundle"])["ok"]


def reindex(folder, remove=False):
    name = "box.history.json"
    data = folder / name
    index = folder / "box.files.json"
    listed = json.loads(index.read_bytes())
    if remove:
        data.unlink()
        del listed["files"][name]
        listed.pop("history", None)
    else:
        listed["files"][name] = hashlib.sha256(data.read_bytes()).hexdigest()
    index.write_text(json.dumps(listed))


def test_older_bundle_reads_as_a_root(workspace):
    first = build()
    reindex(Path(first["bundle"]), remove=True)
    result = three_ways("source", program=first["bundle"], history=True)
    root, = result["history"]
    assert root["source"] == first["source"] and root["parent"] is None
    assert sdk("check", bundle=first["bundle"])["ok"]


@pytest.mark.parametrize("fault", ["change", "cut", "missing", "borrow"])
def test_changed_or_truncated_ledger_is_refused_even_after_reindex(tracked, fault):
    before = build()
    directory = Path(before["bundle"])
    path = directory / "box.history.json"
    old = path.read_bytes()
    after = change(before, '"width": 0.4', '"width": 0.5')
    data = json.loads(path.read_bytes())
    if fault == "change":
        data["entries"][0]["note"] = "another day"
    if fault == "cut":
        data["entries"].pop(0)
    if fault == "missing":
        path.unlink()
    else:
        path.write_bytes(old if fault == "borrow" else json.dumps(data).encode())
        reindex(directory)
    for result in [sdk("check", bundle=after["bundle"]), sdk("source", program=after["bundle"], history=True)]:
        assert result["error"]["code"] == "BAD_BUNDLE"
        assert "history" in result["error"]["message"].lower()
