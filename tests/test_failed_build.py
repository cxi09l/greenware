"""MS-14: a build that misses a target still gives pictures.

It still fails with TARGET_FAILED and the same message, and leaves the last good bundle in out/<name>/ as it was.
What it drew goes to out/<name>.failed/ with its review sheet, marked failed in its own sidecar. picture and measure
read that folder; check, matrix and everything else that takes a bundle refuse it, by its marker and not its name.
A build that meets its targets afterwards clears what Greenware wrote there, and names anything it leaves."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from helpers.three_ways import every_route, sdk, three_ways

ROOT = Path(__file__).resolve().parents[1]
BODY = "a.part(box(.4,.3,.2), group='body', material='wood', at=(0, 0, .1))"


def program(workspace: Path, name: str, targets: str) -> str:
    path = workspace / "programs" / f"{name}.gw.py"
    path.write_text("from greenware import Asset, box\n\n\ndef build(p):\n"
                    f"    a = Asset({name!r})\n    {BODY}\n    a.targets({targets})\n    return a\n",
                    encoding="utf-8")
    return f"programs/{name}.gw.py"


def files(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def missed_message(workspace: Path, name: str) -> str:
    """The message the triangle target gives, as a warning: the build's refusal must say the same."""
    path = program(workspace, name, "triangles={0: 11}, warn=['triangles']")
    (row,) = sdk("build", program=path, out="warned")["measures"]["targets"]
    assert not row["passed"] and row["warning"]
    return row["message"]


def test_a_missed_target_keeps_the_good_bundle_and_writes_what_it_drew(workspace):
    message = missed_message(workspace, "budget")
    path = program(workspace, "budget", "triangles={0: 12}")
    good = sdk("build", program=path)
    assert "error" not in good, good
    before = files(Path(good["bundle"]))

    program(workspace, "budget", "triangles={0: 11}")
    err = every_route("build", program=path)["error"]
    assert err["code"] == "TARGET_FAILED" and err["message"] == message
    assert "out/budget.failed" in err["next"]
    assert "picture" in err["next"] and "measure" in err["next"]
    assert files(Path("out/budget")) == before  # byte for byte

    failed = Path("out/budget.failed")
    held = files(failed)
    assert {"sheet.png", "values.png", "budget.glb", "budget.gw.json", "budget.gw.py", "budget.files.json"} <= set(held)
    inventory = json.loads(held["budget.files.json"])["files"]
    assert "sheet.png" in inventory and "values.png" in inventory  # written the way a good build writes them
    side = json.loads(held["budget.gw.json"])
    assert side["failed"] == [{"target": "triangles", "message": message}]
    assert "failed" not in json.loads(before["budget.gw.json"])


def test_a_first_build_that_misses_leaves_no_bundle(workspace):
    path = program(workspace, "first", "triangles={0: 11}")
    err = sdk("build", program=path)["error"]
    assert err["code"] == "TARGET_FAILED"
    assert not Path("out/first").exists()
    assert (Path("out/first.failed") / "sheet.png").is_file()
    assert not list(Path(".").rglob("revision.json"))  # a failed build keeps no revision


def test_picture_and_measure_read_the_failed_folder(workspace):
    path = program(workspace, "look", "triangles={0: 11}")
    assert sdk("build", program=path)["error"]["code"] == "TARGET_FAILED"
    measured = every_route("measure", bundle="out/look.failed")
    assert measured["levels"][0]["triangles"] == 12
    (row,) = measured["targets"]
    assert row["name"] == "triangles" and not row["passed"] and not row["warning"]
    drawn = every_route("picture", bundle="out/look.failed", views=[{"eye": [1.2, -2, 0.8], "target": [0, 0, 0.1]}])
    assert "error" not in drawn, drawn
    assert Path(drawn["pictures"][0]).is_file()
    sheet = three_ways("picture", bundle="out/look.failed")
    assert "error" not in sheet, sheet


def _refused(answer: dict, message: str) -> None:
    err = answer["error"]
    assert err["code"] == "FAILED_BUNDLE", err
    assert "triangles" in err["message"] and message in err["message"]
    assert "picture" in err["next"] and "measure" in err["next"]


def test_check_and_matrix_refuse_the_failed_folder_and_name_the_target(workspace):
    message = missed_message(workspace, "refuse")
    path = program(workspace, "refuse", "triangles={0: 12}")
    assert "error" not in sdk("build", program=path)
    program(workspace, "refuse", "triangles={0: 11}")
    assert sdk("build", program=path)["error"]["code"] == "TARGET_FAILED"
    _refused(every_route("check", bundle="out/refuse.failed"), message)
    _refused(every_route("matrix", bundle="out/refuse.failed", engines=["three"]), message)
    _refused(three_ways("roblox", bundle="out/refuse.failed"), message)
    _refused(three_ways("check", bundle="out/refuse", against="out/refuse.failed"), message)


def test_a_renamed_copy_is_still_refused(workspace):
    from greenware.bundle.read import read_bundle
    from greenware.errors import GreenwareError

    message = missed_message(workspace, "moved")
    path = program(workspace, "moved", "triangles={0: 11}")
    assert sdk("build", program=path)["error"]["code"] == "TARGET_FAILED"
    copy = Path("elsewhere/moved")
    shutil.copytree("out/moved.failed", copy)
    _refused(three_ways("check", bundle=str(copy)), message)
    _refused(three_ways("matrix", bundle=str(copy), engines=["three"]), message)
    with pytest.raises(GreenwareError) as caught:
        read_bundle(copy)
    assert caught.value.code == "FAILED_BUNDLE"

    # Taking the marker out of the sidecar leaves GLBs that point to another sidecar: refused as damaged.
    stripped = Path("stripped/moved")
    shutil.copytree(copy, stripped)
    side = json.loads((stripped / "moved.gw.json").read_bytes())
    del side["failed"]
    (stripped / "moved.gw.json").write_text(json.dumps(side, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    assert three_ways("check", bundle=str(stripped))["error"]["code"] == "BAD_BUNDLE"


def test_a_bare_failed_sidecar_is_refused_as_an_original(workspace):
    from greenware.bundle.read import open_bundle
    from greenware.errors import GreenwareError

    path = program(workspace, "bare", "triangles={0: 11}")
    assert sdk("build", program=path)["error"]["code"] == "TARGET_FAILED"
    only = Path("only/bare")
    only.mkdir(parents=True)
    for name in ("bare.gw.json", "bare.glb"):
        shutil.copy(Path("out/bare.failed") / name, only / name)
    with pytest.raises(GreenwareError) as caught:
        with open_bundle(only, older=True):
            pass
    assert caught.value.code == "FAILED_BUNDLE"


def test_an_edit_that_misses_a_target_is_put_back_and_leaves_what_it_drew(workspace):
    Path(".greenware").mkdir()  # a workspace, as init makes one: revisions are kept only in a workspace
    Path(".greenware/workspace.json").write_text('{"greenware": "workspace-1", "name": "t"}\n', encoding="utf-8")
    path = program(workspace, "edited", "triangles={0: 12}")
    built = sdk("build", program=path)
    before, bundle = Path(path).read_bytes(), files(Path(built["bundle"]))
    err = sdk("edit", program=path, base=built["source"],
              replacements=[{"old": "triangles={0: 12}", "new": "triangles={0: 11}"}])["error"]
    assert err["code"] == "TARGET_FAILED" and "The edit was not kept" in err["message"]
    assert "out/edited.failed" in err["next"] and "edit again" in err["next"]
    assert Path(path).read_bytes() == before and files(Path(built["bundle"])) == bundle
    held = Path("out/edited.failed/edited.gw.py").read_text(encoding="utf-8")
    assert "triangles={0: 11}" in held  # what the edit drew, though the program was put back


def test_a_good_build_afterwards_removes_the_failed_folder(workspace):
    path = program(workspace, "fixed", "triangles={0: 11}")
    assert sdk("build", program=path)["error"]["code"] == "TARGET_FAILED"
    assert Path("out/fixed.failed").is_dir()
    # A second miss replaces the first: a picture drawn in it is gone with it.
    assert sdk("picture", bundle="out/fixed.failed", views=[{"eye": [1, -2, 1], "target": [0, 0, 0]}])["pictures"]
    assert Path("out/fixed.failed/pictures").is_dir()
    assert sdk("build", program=path)["error"]["code"] == "TARGET_FAILED"
    assert not Path("out/fixed.failed/pictures").exists()
    program(workspace, "fixed", "triangles={0: 12}")
    built = sdk("build", program=path)
    assert "error" not in built, built
    assert not Path("out/fixed.failed").exists()
    assert three_ways("check", bundle=built["bundle"])["ok"] is True


def test_a_check_writes_no_failed_folder(workspace):
    path = program(workspace, "checked", "triangles={0: 12}")
    built = sdk("build", program=path)
    program(workspace, "checked", "triangles={0: 11}")
    # check rebuilds the bundle's own copy, which meets its targets; it never writes beside the bundle.
    assert sdk("check", bundle=built["bundle"])["ok"] is True
    assert not Path("out/checked.failed").exists()


def test_a_folder_not_marked_failed_is_left_alone(workspace):
    path = program(workspace, "mine", "triangles={0: 11}")
    keep = Path("out/mine.failed")
    keep.mkdir(parents=True)
    (keep / "notes.txt").write_text("my own", encoding="utf-8")
    err = sdk("build", program=path)["error"]
    assert err["code"] == "TARGET_FAILED"
    assert files(keep) == {"notes.txt": b"my own"}
    assert "out/mine.failed" in err["next"]


def test_the_importers_refuse_a_failed_sidecar():
    sys.path.insert(0, str(ROOT / "importers" / "shared"))
    try:
        from greenware_failed import refuse_failed
    finally:
        sys.path.pop(0)
    refuse_failed({"asset": "box"})
    with pytest.raises(ValueError, match="missed its targets: triangles at level 0"):
        refuse_failed({"asset": "box", "failed": [{"target": "triangles", "message": "triangles at level 0"}]})
    with pytest.raises(ValueError, match="does not list the targets it missed"):
        refuse_failed({"asset": "box", "failed": None})


def test_read_gives_the_failed_folders_arrays(workspace):
    import greenware

    path = program(workspace, "arrays", "triangles={0: 11}")
    assert sdk("build", program=path)["error"]["code"] == "TARGET_FAILED"
    built = greenware.read("out/arrays.failed")
    assert sum(len(part.indices) for part in built.parts) == 12


def test_both_next_steps_give_the_python_and_the_command_line_forms(workspace):
    path = program(workspace, "forms", "triangles={0: 11}")
    err = sdk("build", program=path)["error"]
    refused = sdk("check", bundle="out/forms.failed")["error"]
    for step in (err["next"], refused["next"]):
        assert "picture(bundle='out/forms.failed')" in step and "greenware picture --bundle 'out/forms.failed'" in step
        assert "measure(bundle='out/forms.failed')" in step and "greenware measure --bundle 'out/forms.failed'" in step
        assert "greenware.read('out/forms.failed')" in step
    assert refused["next"].endswith("A bundle to check, place or run in an engine comes from a build that meets its "
                                    "targets")


def test_files_greenware_did_not_write_stay_through_a_miss_and_a_good_build(workspace):
    path = program(workspace, "kept", "triangles={0: 11}")
    assert sdk("build", program=path)["error"]["code"] == "TARGET_FAILED"
    folder = Path("out/kept.failed")
    (folder / "notes.txt").write_text("mine", encoding="utf-8")
    (folder / "pictures").mkdir()
    (folder / "pictures" / "sketch.png").write_bytes(b"not Greenware's")
    err = sdk("build", program=path)["error"]
    assert err["code"] == "TARGET_FAILED"
    assert "Greenware did not write" in err["next"] and "notes.txt" in err["next"]
    assert (folder / "notes.txt").read_text(encoding="utf-8") == "mine"
    assert (folder / "pictures" / "sketch.png").read_bytes() == b"not Greenware's"
    assert (folder / "sheet.png").is_file()  # the new miss is written beside them

    program(workspace, "kept", "triangles={0: 12}")
    built = sdk("build", program=path)
    assert "error" not in built, built
    assert any("Greenware did not write" in w and "notes.txt" in w for w in built["warnings"])
    assert sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*")) == [
        "notes.txt", "pictures", "pictures/sketch.png"]


def test_a_good_bundle_built_inside_a_failed_folder_is_left_alone(workspace):
    # An asset's name holds no dot, so out/<asset> never ends in .failed. With out= pointed inside a failed
    # folder, the good bundle is a folder within it that its inventory does not list: a later miss keeps it.
    path = program(workspace, "nest", "triangles={0: 11}")
    assert sdk("build", program=path)["error"]["code"] == "TARGET_FAILED"
    program(workspace, "nest", "triangles={0: 12}")
    inner = sdk("build", program=path, out="out/nest.failed")
    assert "error" not in inner, inner
    before = files(Path(inner["bundle"]))
    program(workspace, "nest", "triangles={0: 11}")
    err = sdk("build", program=path)["error"]
    assert err["code"] == "TARGET_FAILED" and "nest" in err["next"]
    assert files(Path(inner["bundle"])) == before
    assert sdk("check", bundle=inner["bundle"])["ok"] is True


@pytest.mark.parametrize("marker", [None, [], "triangles", [{"target": "triangles"}]])
def test_a_wrong_marker_is_refused_as_a_damaged_bundle(workspace, marker):
    from greenware.bundle.read import read_bundle
    from greenware.errors import GreenwareError

    path = program(workspace, "wrong", "triangles={0: 11}")
    assert sdk("build", program=path)["error"]["code"] == "TARGET_FAILED"
    side = Path("out/wrong.failed/wrong.gw.json")
    data = json.loads(side.read_bytes())
    data["failed"] = marker
    side.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for looking in (True, False):
        with pytest.raises(GreenwareError) as caught:
            read_bundle(side.parent, looking=looking)
        assert caught.value.code == "BAD_BUNDLE" and "None" not in caught.value.message
        assert "does not list the targets it missed" in caught.value.message


def _locked(monkeypatch, filename: str) -> None:
    """Greenware cannot remove `filename`, as Windows refuses a file another program holds open."""
    unlink = Path.unlink

    def refuse(self, *args, **kwargs):
        if self.name == filename:
            raise PermissionError(13, "Access is denied", str(self))
        return unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", refuse)


def test_a_miss_that_cannot_clear_the_earlier_one_says_so_and_writes_nothing_beside_it(workspace, monkeypatch):
    path = program(workspace, "stuck", "triangles={0: 11}")
    assert sdk("build", program=path)["error"]["code"] == "TARGET_FAILED"
    folder = Path("out/stuck.failed")
    sheet, side = (folder / "sheet.png").read_bytes(), (folder / "stuck.gw.json").read_bytes()
    _locked(monkeypatch, "sheet.png")
    program(workspace, "stuck", "triangles={0: 10}")
    err = sdk("build", program=path)["error"]
    assert err["code"] == "TARGET_FAILED" and "budget 10" in err["message"]
    assert "What it drew was not kept" in err["next"]
    assert "could not remove: sheet.png (Access is denied)" in err["next"] and "stays marked failed" in err["next"]
    # The old miss keeps its marked sidecar beside the sheet it could not remove, and nothing new is written there.
    assert (folder / "sheet.png").read_bytes() == sheet and (folder / "stuck.gw.json").read_bytes() == side
    assert b"budget 11" in side and sdk("check", bundle=str(folder))["error"]["code"] in ("FAILED_BUNDLE", "BAD_BUNDLE")


def test_a_good_build_that_cannot_clear_a_miss_warns_and_names_the_files(workspace, monkeypatch):
    path = program(workspace, "held", "triangles={0: 11}")
    assert sdk("build", program=path)["error"]["code"] == "TARGET_FAILED"
    assert sdk("picture", bundle="out/held.failed", name="close",
               views=[{"eye": [1, -2, 1], "target": [0, 0, 0]}])["pictures"]
    program(workspace, "held", "triangles={0: 12}")
    with monkeypatch.context() as held:
        _locked(held, "close.png")
        built = sdk("build", program=path)
    assert "error" not in built, built
    (warning,) = [w for w in built["warnings"] if "out/held.failed" in w]
    assert "could not remove: pictures/close.png (Access is denied)" in warning and "stays marked failed" in warning
    folder = Path("out/held.failed")
    assert (folder / "held.gw.json").is_file() and (folder / "pictures/close.png").is_file()
    assert three_ways("check", bundle="out/held.failed")["error"]["code"] in ("FAILED_BUNDLE", "BAD_BUNDLE")
    again = sdk("build", program=path)  # once the file lets go, the next good build clears it
    assert "error" not in again and not any("out/held.failed" in w for w in again["warnings"])
    assert not folder.exists()


def test_the_importers_refuse_a_row_with_no_target_as_damaged():
    sys.path.insert(0, str(ROOT / "importers" / "shared"))
    try:
        from greenware_failed import refuse_failed
    finally:
        sys.path.pop(0)
    for rows in ([{"message": "m"}], [{"target": "", "message": "m"}], [{"target": "triangles"}]):
        with pytest.raises(ValueError, match="does not list the targets it missed"):
            refuse_failed({"asset": "box", "failed": rows})
    copies = {p.read_bytes() for p in (ROOT / "importers").glob("*/*/greenware_failed.py")}
    assert copies == {(ROOT / "importers/shared/greenware_failed.py").read_bytes()}


MANY_MISSES = """import numpy as np
from greenware import Asset, mesh

PARAMS = {"n": 300}


def build(p):
    a = Asset("misses")
    names = [f"g{i}" for i in range(int(p.n))]
    for i, name in enumerate(names):  # one triangle each: open, so each closed target is missed
        a.part(mesh(np.array([[0, 0, 0], [0.1, 0, 0], [0, 0.1, 0]], float), np.array([[0, 1, 2]])),
               group=name, material="wood", at=(0.2 * i, 0, 0))
    a.targets(closed=names)
    return a
"""


def test_many_missed_targets_give_the_first_whole_and_count_the_rest(workspace):
    """MS-15 review: the refusal is held like the report's other long lists. The first misses come whole, then how
    many more and where to read every one: measure on the .failed folder with detail full."""
    from greenware.measure.report import TARGETS_CHARS

    (workspace / "programs" / "misses.gw.py").write_text(MANY_MISSES, encoding="utf-8")
    answer = every_route("build", program="programs/misses.gw.py")
    err = answer["error"]
    assert err["code"] == "TARGET_FAILED"
    assert len(json.dumps(answer, ensure_ascii=False)) < 20_000
    full = sdk("measure", bundle="out/misses.failed", detail="full")
    missed = [row["message"] for row in full["targets"] if not row["passed"] and not row["warning"]]
    assert len(missed) >= 300
    head, sep, tail = err["message"].rpartition("; and ")
    assert sep, err["message"][-300:]
    shown = head.split("; ")
    assert shown == missed[:len(shown)] and 0 < len(shown) < len(missed)
    assert len(head) <= TARGETS_CHARS < len(head) + len("; ") + len(missed[len(shown)])
    assert tail == (f"{len(missed) - len(shown)} more targets missed: "
                    "measure(bundle='out/misses.failed', detail='full') lists every one")
    # A few misses still come whole, as before.
    small = every_route("build", program="programs/misses.gw.py", params={"n": 3})["error"]
    few = sdk("measure", bundle="out/misses.failed", detail="full")["targets"]
    assert small["message"] == "; ".join(row["message"] for row in few if not row["passed"] and not row["warning"])
