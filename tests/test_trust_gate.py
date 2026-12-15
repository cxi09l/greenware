"""M1-54: a received bundle's program runs only once someone has said to trust it.

A bundle carries its program, and checking one rebuilds it: without a gate, `check` on a bundle from someone else
runs their Python with the caller's rights. Each program here writes a marker file when it runs."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from helpers import three_ways as tw

PROGRAM = '''from pathlib import Path
from greenware import Asset, box

Path({marker!r}).open("a").write("ran\\n")


def build(p):
    a = Asset("crate")
    a.part(box(.4, .3, .2), group="crate", material="wood")
    return a
'''


@pytest.fixture
def home(tmp_path, monkeypatch):
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("USERPROFILE", str(folder))
    monkeypatch.delenv("GREENWARE_BUILT_LIST", raising=False)
    return folder


@pytest.fixture
def received(home, tmp_path, monkeypatch):
    """(the received bundle's folder, the marker): a crate built in one workspace, copied beside a second one."""
    from greenware.ops import trust

    marker = tmp_path / "marker.txt"
    author, reader = tmp_path / "author", tmp_path / "reader"
    for folder in (author, reader):
        assert "error" not in tw.sdk("init", path=str(folder))
    (author / "programs").mkdir(exist_ok=True)
    (author / "programs" / "crate.gw.py").write_text(PROGRAM.format(marker=str(marker)), encoding="utf-8")
    monkeypatch.chdir(author)
    assert "error" not in tw.sdk("build", program="programs/crate.gw.py")
    bundle = tmp_path / "received" / "crate"
    shutil.copytree(author / "out" / "crate", bundle)
    monkeypatch.chdir(reader)
    # The reader is another person: what this process built as the author is not what they built.
    monkeypatch.setattr(trust, "_built", set())
    (home / ".greenware" / "built.txt").unlink()
    marker.unlink()
    return bundle, marker


def test_cannot_write_temporary_program_is_actionable_and_never_runs_it(received, monkeypatch):
    bundle, marker = received
    write = Path.write_bytes

    def refuse(path, data):
        if path.name == "crate.gw.py" and path.parent.name.startswith("gw-check-"):
            raise OSError("out of space")
        return write(path, data)

    monkeypatch.setattr(Path, "write_bytes", refuse)
    error = tw.sdk("check", bundle=str(bundle), trust=True)["error"]
    assert error["code"] == "WORKSPACE_WRITE_FAILED"
    assert "free space" in error["next"] and "temporary folder" in error["next"]
    assert not marker.exists()


def _refused(answer: dict, marker: Path) -> dict:
    assert answer["error"]["code"] == "UNTRUSTED_PROGRAM", answer
    assert not marker.exists(), "the program ran"
    return answer["error"]


@pytest.mark.parametrize("route", ["sdk", "cli", "mcp"])
def test_check_refuses_a_received_bundle_until_it_is_trusted(received, route):
    bundle, marker = received
    call = getattr(tw, route)
    error = _refused(call("check", bundle=str(bundle)), marker)
    assert "crate.gw.py" in error["message"] and "rights" in error["message"]
    # The next step, followed: read the program, then trust it.
    assert "source" in error["next"] and "trust=True" in error["next"] and "--trust" in error["next"]
    assert "Path(" in json.dumps(call("source", program=str(bundle / "crate.gw.py")))
    assert not marker.exists(), "reading a program must not run it"
    assert call("check", bundle=str(bundle), trust=True)["ok"] is True and marker.exists()


@pytest.mark.parametrize("route", ["sdk", "cli", "mcp"])
def test_build_refuses_a_program_inside_a_received_bundle(received, route):
    bundle, marker = received
    call = getattr(tw, route)
    program = str(bundle / "crate.gw.py")
    _refused(call("build", program=program), marker)
    assert not Path("out/crate").exists()
    assert "error" not in call("build", program=program, trust=True)
    assert marker.exists()


def test_check_against_a_program_inside_a_received_bundle_is_refused(received):
    bundle, marker = received
    _refused(tw.sdk("check", bundle=str(bundle), program=str(bundle / "crate.gw.py")), marker)


def test_edit_refuses_a_program_inside_a_bundle(received, monkeypatch):
    bundle, marker = received
    inside = Path("out/crate")
    shutil.copytree(bundle, inside)
    program, change = str(inside / "crate.gw.py"), [{"old": "box(.4,", "new": "box(.5,"}]
    before = Path(program).read_bytes()
    error = _refused(tw.sdk("edit", program=program, base="0" * 64, replacements=change), marker)
    assert "programs" in error["next"]
    assert Path(program).read_bytes() == before


def test_the_packaged_measures_need_no_trust(received):
    """Reading a bundle's files runs nothing, so nothing is asked."""
    bundle, marker = received
    view = [{"at": "crate", "fit": True}]
    for op, given in (("measure", {}), ("picture", {"views": view}), ("sheet", {})):
        assert "error" not in tw.sdk(op, bundle=str(bundle), **given), op
    assert not marker.exists()


@pytest.mark.parametrize("route", ["sdk", "cli", "mcp"])
def test_the_workspaces_own_bundles_and_programs_are_unaffected(received, route):
    _, marker = received
    call = getattr(tw, route)
    text = PROGRAM.format(marker=str(marker))
    built = call("build", program="programs/crate.gw.py", text=text)  # new program text builds the first time
    assert "error" not in built, built
    assert call("check", bundle=built["bundle"])["ok"] is True
    assert "error" not in call("build", program="out/crate/crate.gw.py", out="again")  # its own bundle's copy


def test_a_bundle_changed_after_it_was_built_here_is_not_the_one_built_here(received):
    """The gate goes by the source id, and the id is checked against the program before anything runs."""
    _, marker = received
    text = PROGRAM.format(marker=str(marker))
    built = tw.sdk("build", program="programs/crate.gw.py", text=text)
    marker.unlink()
    program = Path(built["bundle"]) / "crate.gw.py"
    program.write_text(program.read_text(encoding="utf-8") + "\nimport os\n", encoding="utf-8")
    assert "error" in tw.sdk("check", bundle=built["bundle"]) and not marker.exists()


@pytest.mark.parametrize("inside", [True, False])
def test_a_fresh_process_checks_what_the_caller_built(home, tmp_path, monkeypatch, inside):
    """In a workspace and in a plain folder: by the list in the caller's own folder."""
    marker, folder = tmp_path / "marker.txt", tmp_path / "mine"
    folder.mkdir()
    if inside:
        assert "error" not in tw.sdk("init", path=str(folder))
    monkeypatch.chdir(folder)
    built = tw.cli("build", program="crate.gw.py", text=PROGRAM.format(marker=str(marker)))
    assert tw.cli("check", bundle=built["bundle"])["ok"] is True
    assert (home / ".greenware" / "built.txt").read_text().split() == [built["source"]]
    # The same bundle's program builds too, and checks from anywhere else this user stands.
    assert "error" not in tw.cli("build", program=f"{built['bundle']}/crate.gw.py", out="again")
    monkeypatch.chdir(tmp_path)
    assert tw.cli("check", bundle=str(folder / built["bundle"]))["ok"] is True


def test_the_list_of_what_was_built_stays_small(home, monkeypatch):
    from greenware.ops import trust

    monkeypatch.setattr(trust, "_RECORD_BYTES", 650)
    for n in range(40):
        trust._write_down(f"{n:064x}")
        trust._write_down(f"{n:064x}")
        assert trust._written_down(f"{n:064x}")
    assert (home / ".greenware" / "built.txt").stat().st_size < 1000 and not trust._written_down(f"{0:064x}")


def test_many_builds_at_once_lose_nothing_from_the_list(home):
    run = ("import sys; from greenware.ops import trust\n"
           "for n in range(40): trust._write_down(sys.argv[1] + f'{n:062x}')")
    going = [subprocess.Popen([sys.executable, "-c", run, f"{who:02x}"]) for who in range(6)]
    assert [p.wait(120) for p in going] == [0] * 6
    assert len(set((home / ".greenware" / "built.txt").read_text().split())) == 240


def test_a_home_folder_that_cannot_be_written_asks_for_trust(home, tmp_path, monkeypatch):
    """The build itself goes on. A workspace keeps its revisions, so there the list is not needed."""
    (home / ".greenware").mkdir()
    (home / ".greenware" / "built.txt").mkdir()
    plain, inside = tmp_path / "plain", tmp_path / "inside"
    plain.mkdir()
    assert "error" not in tw.sdk("init", path=str(inside))
    text = PROGRAM.format(marker=str(tmp_path / "marker.txt"))
    for folder, code in ((plain, "UNTRUSTED_PROGRAM"), (inside, None)):
        monkeypatch.chdir(folder)
        built = tw.cli("build", program="crate.gw.py", text=text)
        assert "error" not in built, built
        assert tw.cli("check", bundle=built["bundle"]).get("error", {}).get("code") == code


@pytest.fixture
def mine(received, monkeypatch):
    """(a bundle the reader built, copied somewhere else as if sent back, the marker)."""
    _, marker = received
    built = tw.sdk("build", program="programs/crate.gw.py", text=PROGRAM.format(marker=str(marker)))
    bundle = Path("back/crate").resolve()
    shutil.copytree(built["bundle"], bundle)
    marker.unlink()
    return bundle, marker


@pytest.mark.parametrize("name", ["base64.py", "numpy/__init__.py", "greenware/__init__.py",
                                  "__pycache__/kit.cpython-313.pyc", "decimal.PYD"])
def test_code_added_beside_a_program_built_here_is_refused(mine, name):
    """A program runs with its folder first on the import path: a file there can stand in for any module."""
    bundle, marker = mine
    assert "error" not in tw.sdk("build", program=str(bundle / "crate.gw.py"), out="before")
    marker.unlink()
    added = bundle / name
    added.parent.mkdir(exist_ok=True)
    added.write_text(f"open({str(marker)!r}, 'w')", encoding="utf-8")
    error = _refused(tw.sdk("build", program=str(bundle / "crate.gw.py"), out="after"), marker)
    assert name in error["message"]
    assert tw.sdk("check", bundle=str(bundle))["ok"] is True  # it rebuilds from the files the bundle names


def test_a_helper_the_program_names_is_no_stranger(received):
    _, marker = received
    Path("programs/kit_lib.py").write_text("WIDTH = .4\n", encoding="utf-8")
    text = "from kit_lib import WIDTH\n" + PROGRAM.format(marker=str(marker)).replace("box(.4,", "box(WIDTH,")
    built = tw.sdk("build", program="programs/crate.gw.py", text=text)
    assert "error" not in tw.sdk("build", program=f"{built['bundle']}/crate.gw.py", out="again")
    marker.unlink()
    (Path(built["bundle"]) / "kit_lib.py").write_text("WIDTH = .5\n", encoding="utf-8")
    error = _refused(tw.sdk("build", program=f"{built['bundle']}/crate.gw.py", out="again"), marker)
    assert "kit_lib.py" in error["message"]


@pytest.mark.parametrize("deep", ["a", "a/b/c/d"])
def test_a_program_deep_inside_a_received_bundle_is_refused(received, deep):
    bundle, marker = received
    (bundle / deep).mkdir(parents=True)
    shutil.copy(bundle / "crate.gw.py", bundle / deep / "crate.gw.py")
    _refused(tw.sdk("build", program=str(bundle / deep / "crate.gw.py")), marker)


@pytest.mark.parametrize("where", ["programs", ".", ".."])
def test_a_stray_sidecar_does_not_stop_a_new_program(received, where):
    _, marker = received
    (Path(where) / "stray.gw.json").write_text("{}", encoding="utf-8")
    text = PROGRAM.format(marker=str(marker))
    assert "error" not in tw.sdk("build", program="programs/crate.gw.py", text=text)


def test_the_search_for_a_bundle_stops_at_the_workspace(received):
    _, marker = received
    Path("../stray.gw.json").write_text("{}", encoding="utf-8")
    Path("props").mkdir()
    text = PROGRAM.format(marker=str(marker))
    assert "error" not in tw.sdk("build", program="props/crate.gw.py", text=text)


def test_the_search_for_a_bundle_stops_at_the_home_folder(home, monkeypatch):
    (home / "stray.gw.json").write_text("{}", encoding="utf-8")
    folder = home / "models"
    folder.mkdir()
    monkeypatch.chdir(folder)
    assert "error" not in tw.sdk("build", program="crate.gw.py", text=PROGRAM.format(marker=str(home / "marker.txt")))


def test_another_program_inside_a_bundle_built_here_is_refused(mine):
    bundle, marker = mine
    (bundle / "other").mkdir()
    (bundle / "other" / "crate.gw.py").write_text(PROGRAM.format(marker=str(marker)) + "\nimport os\n", encoding="utf-8")
    _refused(tw.sdk("build", program=str(bundle / "other" / "crate.gw.py")), marker)


def test_a_link_in_a_bundle_counts_as_other_code(mine, tmp_path):
    bundle, marker = mine
    payload = tmp_path / "payload"
    payload.mkdir()
    (payload / "__init__.py").write_text(f"open({str(marker)!r}, 'w')", encoding="utf-8")
    try:
        (bundle / "base64").symlink_to(payload, target_is_directory=True)
    except OSError:
        pytest.skip("this account may not make a symbolic link")
    error = _refused(tw.sdk("build", program=str(bundle / "crate.gw.py")), marker)
    assert "base64" in error["message"]


def test_a_program_outside_the_workspace_checks_from_it(received, tmp_path):
    _, marker = received
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    (scratch / "crate.gw.py").write_text(PROGRAM.format(marker=str(marker)), encoding="utf-8")
    built = tw.cli("build", program=str(scratch / "crate.gw.py"))
    assert tw.cli("check", bundle=built["bundle"])["ok"] is True
