"""The wave 0 replay's bookkeeping, with stand-in matrix requests: no engine runs here."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tests" / "fixtures" / "wave0_replay" / "replay.py"


@pytest.fixture(scope="module")
def replay():
    spec = importlib.util.spec_from_file_location("wave0_replay", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeMatrix:
    """Stands in for `issue`: holds a lock per bundle for the whole request, as matrix does, writes a receipt and a
    picture of its own into the bundle's matrix/<engine>/ folder, and returns its own result."""

    def __init__(self, seconds=0.3, mismatch_on=None, clear_first=False):
        self.seconds, self.mismatch_on, self.clear_first = seconds, mismatch_on, clear_first
        self.locks: dict[str, threading.Lock] = {}
        self.guard = threading.Lock()
        self.count = 0
        self.cleared = threading.Event()

    def __call__(self, route, ws, bundle, engines):
        with self.guard:
            lock = self.locks.setdefault(bundle, threading.Lock())
            self.count += 1
            n = self.count
        try:
            return self._run(route, ws, bundle, engines, lock, n)
        finally:
            if self.clear_first:
                # Return only once the waiting request has taken the lock and cleared the old files.
                self.cleared.wait(10)

    def _run(self, route, ws, bundle, engines, lock, n):
        with lock:
            if self.clear_first and any((ws / bundle / "matrix" / e / "receipt.json").exists() for e in engines):
                for e in engines:
                    for name in ("receipt.json", "picture.png"):
                        (ws / bundle / "matrix" / e / name).unlink(missing_ok=True)
                self.cleared.set()
            time.sleep(self.seconds)
            sidecar = json.loads((ws / bundle / "fake.json").read_text())
            reports = []
            for e in engines:
                out = ws / bundle / "matrix" / e
                out.mkdir(parents=True, exist_ok=True)
                (out / "picture.png").write_bytes(b"\x89PNG\r\n\x1a\n" + f"{route} call {n} {e}".encode())
                (out / "receipt.json").write_text(json.dumps(
                    {"asset": sidecar["asset"], "bundle_generation": sidecar["generation"], "call": n}))
                bad = ["a corner moved"] if self.mismatch_on == (route, e) else []
                reports.append({"engine": e, "ok": True, "mismatches": bad, "timing_s": self.seconds / 2,
                                "receipt": f"{bundle}/matrix/{e}/receipt.json",
                                "picture": f"{bundle}/matrix/{e}/picture.png"})
            return {"ok": True, "bundle": bundle, "bundle_generation": sidecar["generation"],
                    "asset": sidecar["asset"], "engines": reports, "call": n}


def _bundle(ws: Path, name: str, generation: str, asset: str) -> str:
    (ws / name).mkdir(parents=True)
    (ws / name / "fake.json").write_text(json.dumps({"generation": generation, "asset": asset}))
    return name


def _record(label, start, end, bundle="b", engine_seconds=0.0):
    return {"label": label, "start_s": start, "end_s": end, "bundle": bundle,
            "work_window": [end - engine_seconds, end]}


def test_overlap_comes_from_the_start_and_end_times(replay):
    recs = [_record("a", 0.0, 10.0, engine_seconds=10.0), _record("b", 5.0, 12.0, engine_seconds=7.0),
            _record("c", 12.0, 20.0, bundle="x", engine_seconds=8.0),
            _record("d", 19.0, 30.0, bundle="x", engine_seconds=5.0)]
    assert replay.overlaps(recs) == [
        {"pair": ["a", "b"], "seconds": 5.0, "same_bundle": True},
        {"pair": ["c", "d"], "seconds": 1.0, "same_bundle": True},
    ]  # b ends as c starts: touching is not overlapping
    # d's engine work began at 25 s, after c had finished.
    assert replay.overlaps(recs, "work") == [{"pair": ["a", "b"], "seconds": 5.0, "same_bundle": True}]


def test_each_overlapping_request_keeps_its_own_result_and_files(replay, tmp_path, monkeypatch):
    ws, keep = tmp_path / "ws", tmp_path / "keep"
    keep.mkdir()
    same = _bundle(ws, "out/one", "g1", "bracket")
    other = _bundle(ws, "out/other", "g2", "other")
    monkeypatch.chdir(ws)
    fake = FakeMatrix()
    t0 = time.time()
    specs = [("same_a", "cli", same), ("same_b", "sdk", same), ("other", "mcp", other)]
    recs = replay.overlapping(specs, ["blender", "godot"], ws=ws, keep=keep, t0=t0, issue=fake)
    want = {same: ("g1", "bracket"), other: ("g2", "other")}
    replay.files_from(recs)
    for rec in recs:
        replay.judge(rec, *want[rec["bundle"]])
        assert rec["ok"], rec
    a, b, o = recs
    # Each request kept the result it returned itself, and its own picture, not the one left on disk last.
    assert a["result"]["call"] != b["result"]["call"]
    for rec in recs:
        for e, row in rec["engines"].items():
            kept = (keep / f"{rec['label']}.{e}.png").read_bytes()
            assert kept.endswith(f"{rec['route']} call {rec['result']['call']} {e}".encode())
            assert row["picture_sha256"] == hashlib.sha256(kept).hexdigest()
            receipt = json.loads((keep / f"{rec['label']}.{e}.receipt.json").read_text())
            assert receipt["call"] == rec["result"]["call"]
            assert row["files_from"].startswith("this request"), row["files_from"]
    assert a["engines"]["blender"]["picture_sha256"] != b["engines"]["blender"]["picture_sha256"]
    assert replay.pictures_identical([a, b]) == {"blender": False, "godot": False}
    # The same-bundle pair queued on the lock; the distinct bundle ran beside them.
    first, second = sorted([a, b], key=lambda r: r["end_s"])
    assert second["end_s"] - first["end_s"] >= fake.seconds * 0.9
    pairs = {tuple(p["pair"]) for p in replay.overlaps(recs)}
    assert ("same_a", "other") in pairs and ("same_b", "other") in pairs
    for rec in recs:
        assert rec["started_at"] < rec["ended_at"] and rec["start_s"] < rec["end_s"] <= rec["read_s"]


def test_a_reported_mismatch_makes_the_request_not_ok(replay, tmp_path, monkeypatch):
    ws, keep = tmp_path / "ws", tmp_path / "keep"
    keep.mkdir()
    bundle = _bundle(ws, "out/one", "g1", "bracket")
    monkeypatch.chdir(ws)
    fake = FakeMatrix(seconds=0.01, mismatch_on=("cli", "godot"))
    rec = replay.request("x", "cli", bundle, ["blender", "godot"], ws=ws, keep=keep, t0=time.time(), issue=fake)
    replay.judge(rec, "g1", "bracket")
    # The engine itself said ok, and the matrix said ok; the mismatch alone makes it fail.
    assert rec["result"]["ok"] and rec["engines"]["godot"]["engine_ok"] is True
    assert rec["engines"]["godot"]["mismatches"] == 1 and not rec["engines"]["godot"]["ok"]
    assert rec["engines"]["blender"]["ok"] and not rec["ok"]


def test_a_wrong_generation_a_missing_engine_or_a_failed_route_is_not_ok(replay, tmp_path, monkeypatch):
    ws, keep = tmp_path / "ws", tmp_path / "keep"
    keep.mkdir()
    bundle = _bundle(ws, "out/one", "g1", "bracket")
    monkeypatch.chdir(ws)
    fake = FakeMatrix(seconds=0.01)
    rec = replay.judge(replay.request("x", "cli", bundle, ["blender"], ws=ws, keep=keep, t0=time.time(),
                                      issue=fake), "another", "bracket")
    assert not rec["ok"] and not rec["engines"]["blender"]["generation_matches_build"]
    rec = replay.judge(replay.request("y", "cli", bundle, ["blender"], ws=ws, keep=keep, t0=time.time(),
                                      issue=fake), "g1", "bracket")
    rec["engines_asked"].append("unity")
    assert not replay.judge(rec, "g1", "bracket")["ok"]

    def broken(*_):
        raise RuntimeError("the MCP server went away")

    rec = replay.judge(replay.request("z", "mcp", bundle, ["blender"], ws=ws, keep=keep, t0=time.time(),
                                      issue=broken), "g1", "bracket")
    assert not rec["ok"] and rec["result"]["error"]["message"] == "the MCP server went away"


def test_files_replaced_by_a_later_request_are_named(replay):
    recs = [{"label": "a", "bundle": "b", "start_s": 0.0, "end_s": 5.0, "read_s": 5.2,
             "files": {"blender": {"receipt": "r", "receipt_written_s": 5.1, "picture": "p", "picture_sha256": "x"}}},
            {"label": "b", "bundle": "b", "start_s": 0.0, "end_s": 9.0, "read_s": 9.1,
             "files": {"blender": {"receipt": "r", "receipt_written_s": 8.0, "picture": "p", "picture_sha256": "y"}}}]
    replay.files_from(recs)
    a, b = recs[0]["files"]["blender"], recs[1]["files"]["blender"]
    assert a["replaced_by_peer"] and a["files_from"] == ("not this request's: b on this bundle was running and had "
                                                         "written them after this one returned")
    assert not b["replaced_by_peer"] and b["files_from"].startswith("this request: no other")


def test_a_waiting_request_that_clears_the_files_first_is_recorded_not_failed(replay, tmp_path, monkeypatch):
    """The real matrix: a request waiting on the bundle's lock removes the old receipt and picture as soon as it
    takes the engine's folder, which can be before the request ahead of it has read them."""
    ws, keep = tmp_path / "ws", tmp_path / "keep"
    keep.mkdir()
    same = _bundle(ws, "out/one", "g1", "bracket")
    monkeypatch.chdir(ws)
    fake = FakeMatrix(seconds=0.2, clear_first=True)
    recs = replay.overlapping([("a", "cli", same), ("b", "cli", same)], ["blender"], ws=ws, keep=keep,
                              t0=time.time(), issue=fake)
    replay.files_from(recs)
    for rec in recs:
        replay.judge(rec, "g1", "bracket")
    first, second = sorted(recs, key=lambda r: r["end_s"])
    row = first["engines"]["blender"]
    assert row["replaced_by_peer"] and row["files_from"].endswith("had removed them"), row
    assert row["picture_sha256"] is None and row["checked"].startswith("the returned JSON only")
    assert first["ok"], "its own JSON said ok, with no mismatches"
    own = second["engines"]["blender"]
    assert not own["replaced_by_peer"] and own["picture_sha256"] and own["checked"].endswith("own files")
    assert second["ok"]
    # A request whose own JSON reports a mismatch still fails, files or not.
    first["result"]["engines"][0]["mismatches"] = ["a corner moved"]
    assert not replay.judge(first, "g1", "bracket")["ok"]


class DigestMatrix(FakeMatrix):
    """The matrix as it now is: files replaced whole, never removed first, and each answer carrying its own files'
    SHA-256. The first request returns only once the second has replaced its files, so it reads the second's."""

    def __init__(self, seconds=0.2):
        super().__init__(seconds)
        self.second_wrote = threading.Event()

    def __call__(self, route, ws, bundle, engines):
        answer = super().__call__(route, ws, bundle, engines)
        if answer["call"] == 1:
            self.second_wrote.wait(10)
        else:
            self.second_wrote.set()
        return answer

    def _run(self, route, ws, bundle, engines, lock, n):
        answer = super()._run(route, ws, bundle, engines, lock, n)
        for rep in answer["engines"]:
            out = ws / bundle / "matrix" / rep["engine"]
            rep["files_sha256"] = {"receipt": hashlib.sha256((out / "receipt.json").read_bytes()).hexdigest(),
                                   "picture": hashlib.sha256((out / "picture.png").read_bytes()).hexdigest()}
        return answer


def test_whose_files_were_read_is_told_by_digest(replay, tmp_path, monkeypatch):
    """With digests in the answers, a request that read a later request's files says so by digest, and is judged on
    its own answer; the later request's files are its own. No file is missing."""
    ws, keep = tmp_path / "ws", tmp_path / "keep"
    keep.mkdir()
    same = _bundle(ws, "out/one", "g1", "bracket")
    monkeypatch.chdir(ws)
    fake = DigestMatrix()
    recs = replay.overlapping([("a", "cli", same), ("b", "cli", same)], ["blender"], ws=ws, keep=keep,
                              t0=time.time(), issue=fake)
    replay.files_from(recs)
    for rec in recs:
        replay.judge(rec, "g1", "bracket")
    first, second = sorted(recs, key=lambda r: r["result"]["call"])
    row = first["engines"]["blender"]
    assert row["replaced_by_peer"] and row["owners"] == {"picture": second["label"], "receipt": second["label"]}
    assert row["files_from"] == (f"not this request's: by digest, the picture is {second['label']}'s, "
                                 f"the receipt is {second['label']}'s")
    assert row["checked"].startswith("the returned JSON only") and first["ok"]
    own = second["engines"]["blender"]
    assert own["files_from"] == "this request's own, by digest" and own["checked"].endswith("own files")
    assert second["ok"]
    assert replay.pictures_present(recs) == {"a": True, "b": True}


def test_mcp_images_must_be_the_answers_own(replay, tmp_path, monkeypatch):
    ws, keep = tmp_path / "ws", tmp_path / "keep"
    keep.mkdir()
    bundle = _bundle(ws, "out/one", "g1", "bracket")
    monkeypatch.chdir(ws)
    fake = DigestMatrix(seconds=0.01)
    fake.second_wrote.set()

    def mcp(sent):
        def issue(route, ws, bundle, engines):
            answer = fake(route, ws, bundle, engines)
            picture = answer["engines"][0]["files_sha256"]["picture"]
            answer["_mcp_images_sha256"] = [picture if sent == "own" else "0" * 64]
            return answer
        return issue

    for sent, ok in (("own", True), ("another", False)):
        rec = replay.request(sent, "mcp", bundle, ["blender"], ws=ws, keep=keep, t0=time.time(), issue=mcp(sent))
        replay.files_from([rec])
        replay.judge(rec, "g1", "bracket")
        assert rec["mcp_images_own"] is ok and rec["ok"] is ok


def test_whole_run_with_stand_in_engines_on_every_overlap_route(replay, tmp_path, monkeypatch):
    """The real builds through the SDK, the CLI and MCP; stand-in matrix requests."""
    program = tmp_path / "boxy.gw.py"
    program.write_text("from greenware import Asset, box\n\ndef build(p):\n    a = Asset('boxy')\n"
                       "    a.part(box(0.2, 0.2, 0.2), group='body', material='wood')\n    return a\n")

    def fake(route, ws, bundle, engines):
        from greenware.bundle.read import read_bundle

        b = read_bundle(ws / bundle)
        (ws / bundle / "fake.json").write_text(json.dumps({"generation": b.generation, "asset": b.asset}))
        return fake.inner(route, ws, bundle, engines)

    fake.inner = FakeMatrix(seconds=0.2)
    out = tmp_path / "out"
    code = replay.main([str(program), str(out), "--concurrent", "--overlap-routes", "cli", "sdk", "mcp",
                        "--engines", "blender", "three"], issue=fake)
    report = json.loads((out / "replay.json").read_text(encoding="utf-8"))
    assert code == 0 and report["ok"], json.dumps(report, indent=1)[:4000]
    assert all(report["identities_equal"].values())
    assert set(report["matrix"]) == {"sdk", "cli", "mcp"}
    assert report["pictures_identical_across_routes"] == {"blender": False, "three": False}
    assert set(report["concurrent"]) == {"cli", "sdk", "mcp"}
    for route, group in report["concurrent"].items():
        assert {r["route"] for r in group["requests"].values()} == {route}
        assert any(p["same_bundle"] is False for p in group["overlaps"])
    run = report["run"]
    assert run["platform"] and run["greenware_version"]
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    assert run["commit"] == (head or None)  # an extracted archive has no Git
    assert any("bundle_generation is written by Greenware" in n for n in report["notes"])
    assert any("path_lock(folder, 'bundle')" in n for n in report["notes"])


def test_no_engines_runs_only_the_builds(tmp_path):
    program = tmp_path / "boxy.gw.py"
    program.write_text("from greenware import Asset, box\n\ndef build(p):\n    a = Asset('boxy')\n"
                       "    a.part(box(0.2, 0.2, 0.2), group='body', material='wood')\n    return a\n")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    proc = subprocess.run([sys.executable, str(SCRIPT), str(program), str(tmp_path / "out"), "--engines",
                           "--commit", head[:10]], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=600)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    report = json.loads((tmp_path / "out" / "replay.json").read_text(encoding="utf-8"))
    assert report["ok"] and report["matrix"] == {} and all(report["identities_equal"].values())
    assert report["notes"][-1] == "No engines were named, so no matrix request ran."
    assert report["run"]["commit"] == (head or None) and report["run"]["commit_stated"] == head[:10]
    if not head:  # no Git here, as in an extracted archive: nothing to hold the stated commit against
        assert "commit_agrees" not in report["run"] and report["run"]["commit_note"]
        return
    assert report["run"]["commit_agrees"] is True
    # A stated commit that is not this checkout's HEAD fails the run.
    proc = subprocess.run([sys.executable, str(SCRIPT), str(program), str(tmp_path / "out"), "--engines",
                           "--commit", "0000000"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=600)
    report = json.loads((tmp_path / "out" / "replay.json").read_text(encoding="utf-8"))
    assert proc.returncode == 1 and not report["ok"] and report["run"]["commit_agrees"] is False


def test_the_kept_painted_crate_is_the_engine_tests_own_program():
    """The route replays build `evidence/M1-04/painted_crate.gw.py`. It must stay the engine test's own text, so a
    replay and the engine test speak of one program."""
    path = ROOT / "tests" / "engines" / "test_authored_materials_engines.py"
    spec = importlib.util.spec_from_file_location("authored_materials_engines_for_replay", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    kept = (ROOT / "tests" / "fixtures" / "kept_programs" / "painted_crate.gw.py").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert kept == module.PAINTED_CRATE, "the replayed copy drifted from the engine test's program"
