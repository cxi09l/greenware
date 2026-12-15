"""Only independently authored scene programs opt in to concurrent execution."""
from pathlib import Path
from threading import Barrier

from helpers.three_ways import sdk
from test_save import tree
from test_scene_program import PROGRAM, ran, read, write, received, names


def test_an_opt_in_pair_overlaps_and_publishes_the_same_review_once(ran, monkeypatch):
    from greenware.run import native

    # The lamp and bench deliberately share a diagnostic log in the conventional fixture. Give
    # the workers independent inputs here and count the actual invocations on the host.
    for path in ("programs/lamp.gw.py", "programs/props/bench.gw.py"):
        write(path, "\n".join(line for line in read(path).splitlines() if not line.startswith("Path(")))
    before = sdk("build", program=PROGRAM)
    assert "error" not in before, before
    calls = []
    both = Barrier(2, timeout=10)
    real = native.run_program

    def record(path, params):
        if not path.name.endswith(".scene.gw.py"):
            calls.append(path.name)
            both.wait()
        return real(path, params)

    monkeypatch.setenv("GREENWARE_SCENE_JOBS", "2")
    monkeypatch.setattr(native, "run_program", record)
    after = sdk("build", program=PROGRAM, out="parallel")
    assert "error" not in after, after
    assert sorted(calls) == ["bench.gw.py", "lamp.gw.py"]
    assert before["bundle_generation"] == after["bundle_generation"]
    assert tree(before["bundle"]) == tree(after["bundle"])
    assert sdk("check", bundle=after["bundle"])["ok"]
    assert len(calls) == 4


def test_first_placed_error_wins_and_the_next_batch_never_starts(ran, monkeypatch):
    monkeypatch.setenv("GREENWARE_SCENE_JOBS", "2")
    good = sdk("build", program=PROGRAM)
    before = tree(good["bundle"])
    marker = Path("last.txt").resolve()
    write("programs/last.gw.py", f'from pathlib import Path\nPath({str(marker)!r}).write_text("unexpected")')
    write(PROGRAM, read(PROGRAM).replace("    return scene", '    scene.place(scene.asset("last.gw.py"))\n    return scene'))
    write("programs/lamp.gw.py", 'import time\ntime.sleep(.1)\nraise ValueError("first problem")')
    write("programs/props/bench.gw.py", 'raise ValueError("second problem")')
    broken = sdk("build", program=PROGRAM)
    assert "first problem" in broken["error"]["message"]
    assert not marker.exists() and tree(good["bundle"]) == before


def test_only_bounded_numeric_choices_are_accepted(ran, monkeypatch):
    monkeypatch.setenv("GREENWARE_SCENE_JOBS", "10000")
    result = sdk("build", program=PROGRAM)
    assert result["error"]["code"] == "BAD_ARGUMENT" and "GREENWARE_SCENE_JOBS" in result["error"]["next"]
    assert names(ran) == []


def test_a_received_program_still_refuses_before_any_of_its_peers_run(received, monkeypatch):
    monkeypatch.setenv("GREENWARE_SCENE_JOBS", "4")
    result = sdk("build", program=PROGRAM)
    assert result["error"]["code"] == "UNTRUSTED_PROGRAM" and names(received) == []


def test_a_later_batch_rechecks_the_programs_source(ran, monkeypatch):
    monkeypatch.setenv("GREENWARE_SCENE_JOBS", "2")
    marker = Path("unexpected.txt").resolve()
    later = Path("programs/other/last.gw.py")
    later.parent.mkdir()
    write(later, f'from pathlib import Path\nPath({str(marker)!r}).write_text("unexpected")')
    write(PROGRAM, read(PROGRAM).replace("    return scene",
          '    scene.place(scene.asset("other/last.gw.py"))\n    return scene'))
    evidence = later.resolve().with_suffix(".json")
    lamp = Path("programs/lamp.gw.py")
    write(lamp, read(lamp) + f"\nPath({str(evidence)!r}).write_text('{{}}')\n")
    result = sdk("build", program=PROGRAM)
    assert evidence.exists()
    assert result["error"]["code"] == "UNTRUSTED_PROGRAM" and "last.gw.py" in result["error"]["message"]
    assert not marker.exists()
