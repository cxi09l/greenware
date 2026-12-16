"""Exercise the standalone benchmark with a local, unmetered adapter."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("run_trial", Path(__file__).resolve().parents[1]
                                              / "tools/benchmark/run_benchmark.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)

RATES = {"input": 5, "read": 1, "write": 10, "output": 20}
COUNTS = {"input": 1000, "read": 700, "write": 50, "output": 120, "reasoning": 90}


def test_inclusive_tokens_and_missing_fields():
    usage = runner.account(COUNTS, RATES)
    assert usage["uncached"] == 250 and usage["hit_fraction"] == .7
    assert usage["estimated_usd"] == "0.00485"
    assert runner.account({"input": 2, "output": 3}, RATES)["estimated_usd"] is None
    assert runner.account(dict(COUNTS, reasoning=None), RATES)["reasoning"] is None


@pytest.mark.parametrize("bad", [{"read": 960}, {"reasoning": 121}, {"input": -1}, {"write": True}])
def test_bad_counts(bad):
    with pytest.raises(ValueError):
        runner.account({**COUNTS, **bad}, RATES)


def test_trial_keeps_failures_and_times_one_adapter_at_a_time(tmp_path):
    workspace, results = tmp_path / "job", tmp_path / "results"
    workspace.mkdir()
    (workspace / "task").write_text("sample", encoding="utf8")
    (workspace / "view").write_text("front", encoding="utf8")
    config = dict.fromkeys(runner.FIELDS, "fixture")
    config.update(id="first", phase="initial", assisted=False, command=[sys.executable, "-c", "exit(2)"],
                  checks={"environment": True}, rates_date="2026-01-01", usd_per_million=RATES,
                  inputs={"prompt": "task", "camera": "view"})
    with runner.exclusive(tmp_path):
        with pytest.raises(FileExistsError):
            with runner.exclusive(tmp_path):
                pytest.fail("entered a held lock")
    failed = runner.run(config, results, workspace)
    assert not failed["accounted"] and not failed["exported"] and failed["exit"] == 2
    assert (results / "first/receipt.json").exists()
    usage = json.dumps({**COUNTS, "build_seconds": [0.0, 0.001]})
    adapter = f"""
from pathlib import Path
import struct
Path('metrics.json').write_text({usage!r})
data = b'{{"meshes":[{{}}]}} '
assert len(data) % 4 == 0
Path('result.glb').write_bytes(struct.pack('<4sIII4s', b'glTF', 2, 20+len(data), len(data), b'JSON') + data)
print('PRIVATE_DIAGNOSTIC')
"""
    config.update(phase="recovery", assisted=True, id="again", parent="first",
                  command=[sys.executable, "-c", adapter])
    config["inputs"]["source"] = "task"
    recovered = runner.run(config, results, workspace)
    assert recovered["exported"] and recovered["accounted"] and recovered["assisted"]
    assert recovered["retries"] == 1 and recovered["tokens"]["estimated_usd"] == "0.00485"
    assert recovered["first_export_seconds"] <= recovered["wall_seconds"]
    receipt = (results / "again/receipt.json").read_text(encoding="utf8")
    assert "PRIVATE_DIAGNOSTIC" not in receipt and "command" not in receipt
    with pytest.raises(ValueError, match="fresh"):
        runner.run(config, results, workspace)
