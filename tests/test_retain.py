"""scripts/retain.py keeps raw evidence outside Git with a manifest of digests, and checks it again later."""
from __future__ import annotations

import hashlib
import json
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "retain.py"


@pytest.fixture
def retain():
    return runpy.run_path(str(SCRIPT))


def _source(root: Path) -> Path:
    src = root / "raw"
    for name, data in {"b/picture.png": b"\x89PNG one", "a.json": b"{}", "b/c/log.txt": b"log\n",
                       "Z.txt": b"capital"}.items():
        (src / name).parent.mkdir(parents=True, exist_ok=True)
        (src / name).write_bytes(data)
    return src


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, timeout=60)


def test_retain_copies_writes_a_sorted_manifest_and_prints_one_line(tmp_path):
    src = _source(tmp_path)
    proc = _run(str(src), str(tmp_path / "kept"))
    assert proc.returncode == 0, proc.stderr
    (line,) = proc.stdout.splitlines()
    info = json.loads(line)
    kept = tmp_path / "kept"
    manifest = (kept / "MANIFEST.sha256").read_bytes()
    assert info == {"location": info["location"], "files": 4, "bytes": 8 + 2 + 4 + 7,
                    "manifest_sha256": hashlib.sha256(manifest).hexdigest()}
    assert b"\r" not in manifest
    rows = [r.split("  ") for r in manifest.decode().splitlines()]
    assert [name for _, name in rows] == sorted(["a.json", "b/picture.png", "b/c/log.txt", "Z.txt"])
    for digest, name in rows:
        assert digest == hashlib.sha256((src / name).read_bytes()).hexdigest()
        assert (kept / name).read_bytes() == (src / name).read_bytes()
    # The same tree gives the same manifest, byte for byte.
    assert _run(str(src), str(tmp_path / "again")).returncode == 0
    assert (tmp_path / "again" / "MANIFEST.sha256").read_bytes() == manifest
    # A fresh copy verifies, and an existing destination is refused rather than mixed.
    assert _run("verify", str(kept)).returncode == 0
    refused = _run(str(src), str(kept))
    assert refused.returncode == 1 and "already exists" in refused.stderr


def test_location_writes_the_home_folder_as_a_tilde(retain):
    assert retain["home_written"](Path.home() / "evidence" / "x") == "~/evidence/x"


def test_a_copy_that_differs_fails_and_leaves_no_destination(tmp_path, retain):
    src = _source(tmp_path)

    def bad_copy(source, target):
        shutil.copy2(source, target)
        if source.name == "log.txt":
            Path(target).write_bytes(b"changed")

    with pytest.raises(RuntimeError, match="b/c/log.txt differs from its source"):
        retain["retain"](src, tmp_path / "kept", copy=bad_copy)
    assert not (tmp_path / "kept").exists()
    assert [p.name for p in tmp_path.iterdir()] == ["raw"], "no staging folder is left behind"


def test_verify_names_each_changed_missing_and_extra_file(tmp_path):
    src = _source(tmp_path)
    kept = tmp_path / "kept"
    assert _run(str(src), str(kept)).returncode == 0
    (kept / "a.json").write_bytes(b"{ }")
    (kept / "b" / "picture.png").unlink()
    (kept / "b" / "c" / "new.txt").write_text("not listed")
    proc = _run("verify", str(kept))
    assert proc.returncode == 1
    assert proc.stdout.splitlines() == ["changed: a.json", "extra: b/c/new.txt", "missing: b/picture.png"]


def test_verify_without_a_manifest_cannot_pass(tmp_path):
    src = _source(tmp_path)
    proc = _run("verify", str(src))
    assert proc.returncode == 2 and "cannot verify" in proc.stderr
