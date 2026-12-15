"""A retry must earn its own picture, even when an earlier capture succeeded."""
import json
from pathlib import Path

import pytest
from PIL import Image

from greenware.errors import GreenwareError
from greenware.matrix import run


@pytest.mark.parametrize("failure", ["capture exit", "headless exit", "bad image", "old capture id"])
def test_failed_godot_retry_preserves_diagnostics_without_publishing_a_picture(tmp_path, monkeypatch, failure):
    attempt = "good"
    capture_dirs = []
    dest = tmp_path / "matrix"

    def simulated_engine(self, cmd, label, cwd=None):
        self.logs.append(f"{attempt}: {label}")
        self.flush()
        if "--headless" in cmd:
            (self.out / "receipt.json").write_text('{"picture":""}')
            return int(attempt == "headless exit")
        capture = Path(cmd[-2])
        capture_dirs.append(capture)
        capture.mkdir(parents=True, exist_ok=True)
        if attempt == "capture exit":
            return 1
        image = capture / "picture.png"
        if attempt == "bad image":
            image.write_bytes(b"incomplete render")
        else:
            Image.new("RGB", (2, 2)).save(image)
        info = {"renderer": "test renderer", "capture_id": capture.name}
        if attempt == "old capture id":
            info["capture_id"] = capture_dirs[0].name
        (capture / "picture.json").write_text(json.dumps(info))
        return 0

    monkeypatch.setattr(run, "engine_path", lambda _: tmp_path / "godot")
    monkeypatch.setattr(run.Runner, "run", simulated_engine)
    receipt, _ = run.run_engine("godot", tmp_path, dest)
    assert receipt["renderer"] == "test renderer" and (dest / receipt["picture"]).is_file()
    attempt = failure
    with pytest.raises(GreenwareError, match="ENGINE_FAILED"):
        run.run_engine("godot", tmp_path, dest)
    assert not (dest / "picture.png").exists()
    assert failure in (dest / "log.txt").read_text()
    assert len(set(capture_dirs)) == len(capture_dirs)
