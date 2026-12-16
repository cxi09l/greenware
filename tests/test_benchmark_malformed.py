"""An unusable export and unusable usage data must still leave a failure receipt."""
import importlib.util
import json
import sys
from pathlib import Path


def test_nested_json_does_not_discard_the_run(tmp_path):
    spec = importlib.util.spec_from_file_location("bench", Path(__file__).resolve().parents[1]
                                                  / "tools/benchmark/run_benchmark.py")
    bench = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bench)
    adapter = """
from pathlib import Path
import struct
data = b'[' * 12000 + b']' * 12000
Path('metrics.json').write_bytes(data)
Path('result.glb').write_bytes(struct.pack('<4sIII4s', b'glTF', 2, 20+len(data), len(data), b'JSON') + data)
"""
    work = tmp_path / "working"
    work.mkdir()
    (work / "input").write_bytes(b"input")
    config = dict.fromkeys(bench.FIELDS, "fixture")
    config.update(id="nested", phase="initial", assisted=False, command=[sys.executable, "-c", adapter],
                  checks={"prepared": True}, rates_date="2026-01-01", usd_per_million=dict.fromkeys(bench.RATES, 0),
                  inputs={"prompt": "input", "camera": "input"})
    receipt = bench.run(config, tmp_path / "evidence", work)
    assert receipt["exit"] == 0 and not receipt["exported"] and not receipt["accounted"]
    assert receipt == json.loads((tmp_path / "evidence/nested/receipt.json").read_bytes())
