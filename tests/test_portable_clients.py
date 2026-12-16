"""Exercise shell-independent inputs and low-coverage comparison failures."""
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import greenware as gw
from greenware.ops import cli
from greenware.matrix.sheet import compare_view, view_faults


def test_sdk_describes_results_without_an_asset():
    assert "capabilities" in gw.discover.result_fields()["DiscoverResult"]
    assert "cameras" in gw.picture.result_fields()["CameraPictureResult"]
    assert "warnings" in gw.build.result_fields()["BuildResult"]
    assert gw.discover(capabilities=True).capabilities["greenware"] == gw.__version__


def test_utf8_file_arguments(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    folder = Path("módèles 風")
    folder.mkdir()
    (folder / "settings.json").write_bytes(b'\xef\xbb\xbf{\r\n  "width": 1.25\r\n}')
    (folder / "edits.json").write_text('[{"old":"oak","new":"ash"}]', encoding="utf-8")
    seen = []
    monkeypatch.setattr(cli, "_run", lambda fn, as_json, kwargs: seen.append(kwargs) or 0)
    assert cli.main(["edit", "--program", "one.gw.py", "--base", "a"*64, "--replacements",
                     "@módèles 風/edits.json", "--params", "@módèles 風/settings.json"]) == 0
    assert seen[0]["params"] == {"width": 1.25}
    assert seen[0]["replacements"] == [{"old": "oak", "new": "ash"}]
    for bad in ["@../unsafe.json", "@missing.json", "@bad.json"]:
        Path("bad.json").write_bytes(b"\xffprivate")
        assert cli.main(["picture", "--bundle", "out/test", "--views", bad, "--json"]) == 2
        response = capsys.readouterr().out
        assert "private" not in response and json.loads(response)["error"]["code"] == "BAD_ARGUMENT"
    assert len(seen) == 1


def test_thin_outline_stays_failed_and_reports_occupancy():
    ref = np.zeros((16, 16, 4), dtype=np.uint8)
    ref[6, 2:14] = 255
    got = np.roll(ref, 1, axis=0)
    result = compare_view(got, ref, np.zeros((16, 16), dtype=int), {0: "rail"})
    assert result["outline"] == 1
    assert result["sampling"]["sheet"] == {"pixels": 12, "mean_cross_section_px": 1}
    assert "pixel sampling" in view_faults("top", "three", result)[0]
    assert "sampling" not in compare_view(ref, ref, np.zeros((16, 16), dtype=int), {0: "rail"})


@pytest.mark.parametrize("op,kind", [("discover", "free"), ("build", "shared"), ("matrix", "alone"),
                                     ("roblox", "alone"), ("unknown", "alone")])
def test_queue_one_invocation(monkeypatch, op, kind, tmp_path):
    script = Path(__file__).parents[1] / "scripts/one_at_a_time.py"
    spec = importlib.util.spec_from_file_location("queue_test", script)
    q = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(q)
    held = []
    monkeypatch.setattr(q, "take", lambda path: (held.append("alone") or tmp_path, 0))
    monkeypatch.setattr(q, "take_shared", lambda path: (held.append("shared") or tmp_path, 0))
    monkeypatch.setattr(q, "keep_fresh", lambda path: None)
    monkeypatch.setattr(q, "_free", lambda path: None)
    monkeypatch.setattr(q.subprocess, "run", lambda args: SimpleNamespace(returncode=7))
    assert q.main(["--greenware", op]) == 7
    assert held == ([] if kind == "free" else [kind])


@pytest.mark.skipif(os.name == "nt", reason="POSIX venv launchers use symlinks")
def test_queue_preserves_virtual_environment_launcher(tmp_path, monkeypatch):
    script = Path(__file__).parents[1] / "scripts/one_at_a_time.py"
    spec = importlib.util.spec_from_file_location("queue_symlink", script)
    q = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(q)
    monkeypatch.chdir(tmp_path)
    real = tmp_path / "python3"
    real.touch()
    launcher = Path("env/bin/python")
    launcher.parent.mkdir(parents=True)
    launcher.symlink_to(real)
    assert q.resolved([str(launcher), "-V"]) == [str(tmp_path / launcher), "-V"]
