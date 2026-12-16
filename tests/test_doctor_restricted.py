from pathlib import Path


def test_smoke_uses_the_owner_state_area_when_restricted(tmp_path, monkeypatch):
    from greenware import scratch
    from greenware.ops import doctor

    state = tmp_path / "owner"
    state.mkdir()
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(state / "built.txt"))
    monkeypatch.setattr(scratch, "_restricted_windows_process", lambda: True)
    seen = []
    real = doctor.subprocess.run

    def record(args, **kwargs):
        seen.append(Path(kwargs["cwd"]))
        if "build" in args:
            assert (seen[-1] / ".greenware/workspace.json").is_file()
        return real(args, **kwargs)

    monkeypatch.setattr(doctor.subprocess, "run", record)
    outcome = doctor._smoke(__import__("greenware").__version__)
    assert outcome["verified"]
    assert seen and all(folder.is_relative_to(state) for folder in seen)
    assert not any(state.iterdir())
