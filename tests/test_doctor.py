"""The client health check must work without launching an unrelated executable."""
import json
import sys
import sysconfig

import pytest
from pathlib import Path

from greenware.ops import cli


def test_missing_command_and_denied_storage(monkeypatch, capsys, tmp_path):
    from greenware.ops import doctor
    from greenware.ops import trust

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(doctor.shutil, "which", lambda _: None)
    monkeypatch.setattr(trust, "probe_record", lambda: "Storage denied. Choose writable private storage.")
    assert cli.main(["doctor", "--json"]) != 0
    result = json.loads(capsys.readouterr().out)
    assert result["interpreter"] == sys.executable
    assert result["version"] and result["package"]
    assert not result["ok"] and any("Storage denied" in line for line in result["issues"])
    assert any("python -m greenware" in line for line in result["issues"])
    assert not list(tmp_path.iterdir())


def test_unrelated_launcher_is_never_executed(tmp_path, monkeypatch):
    from greenware.ops import doctor

    fake = tmp_path / "greenware"
    fake.write_text("invalid", encoding="utf8")
    monkeypatch.setattr(doctor.shutil, "which", lambda _: str(fake))
    monkeypatch.setattr(doctor.subprocess, "run", lambda *a, **kw: pytest.fail("executed launcher"))
    result = doctor.doctor()
    assert not result.ok
    assert any("different" in line for line in result.issues)


def test_missing_optional_readers_are_informational(tmp_path, monkeypatch, capsys):
    from greenware.guide import catalog
    from greenware.ops import doctor

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(tmp_path / "state" / "built.txt"))
    monkeypatch.setattr(doctor.shutil, "which", lambda _: str(Path(sysconfig.get_path("scripts")) / "greenware"))
    monkeypatch.setattr(catalog, "capabilities_report", lambda: {"engines": {"unity": False}, "workspace": {"root": None}})
    assert cli.main(["doctor", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] and not result["engines"]["unity"]
    assert result["smoke"] is None


def test_smoke_checks_a_fresh_build_without_touching_existing_work(tmp_path, monkeypatch):
    from greenware.ops import doctor

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(doctor.shutil, "which", lambda _: str(Path(sysconfig.get_path("scripts")) / "greenware"))
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(tmp_path / "state" / "built.txt"))
    existing = tmp_path / "programs" / "probe.gw.py"
    existing.parent.mkdir()
    existing.write_bytes(b"keep me")
    result = doctor.doctor(smoke=True)
    assert result.ok, result.issues
    assert result.smoke["verified"] and result.smoke["preview"][0] > 0
    assert existing.read_bytes() == b"keep me"
    assert sorted(f.name for f in tmp_path.iterdir()) == ["programs", "state"]


def test_doctor_notes_missing_playwright_when_chrome_is_found(tmp_path, monkeypatch, capsys):
    from greenware.guide import catalog
    from greenware.ops import doctor

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(tmp_path / "state" / "built.txt"))
    monkeypatch.setattr(doctor.shutil, "which", lambda _: str(Path(sysconfig.get_path("scripts")) / "greenware"))
    monkeypatch.setattr(
        catalog,
        "capabilities_report",
        lambda: {
            "engines": {"blender": True, "three": True},
            "targets": {"runnable": ["blender", "roblox"]},
            "workspace": {"root": None},
        },
    )
    assert cli.main(["doctor"]) == 0
    out = capsys.readouterr().out
    assert "Readers    blender, roblox (optional)" in out
    assert "three" not in out.split("Note")[0]
    assert 'greenware[three]' in out
    assert cli.main(["doctor", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["engines"]["three"] is True
    assert payload["runnable"] == ["blender", "roblox"]
