"""Engine and editor paths give advice that works on the system they run on (Windows, macOS and Linux)."""
import json
import plistlib
import sys
from pathlib import Path

import pytest

ENGINE_VARIABLES = ("GREENWARE_UNREAL", "GREENWARE_UNITY", "GREENWARE_GODOT", "GREENWARE_BLENDER",
                    "GREENWARE_CHROME", "GREENWARE_ROBLOX")


@pytest.fixture
def no_engines(workspace, monkeypatch):
    for name in ENGINE_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    (workspace / "engines.local.json").write_text("{}", encoding="utf-8")
    return workspace


def _program(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    path.chmod(0o755)
    return path


def _set_home(monkeypatch, home: Path) -> None:
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))


def test_studio_on_linux_says_where_it_runs_instead_of_asking_for_an_install(no_engines, monkeypatch):
    from greenware.errors import GreenwareError
    from greenware.matrix import engines  # noqa: F401 - import numpy before patching sys.platform
    from greenware.ops import roblox_studio_path
    from greenware.ops.roblox_studio_path import studio_path

    monkeypatch.setattr(roblox_studio_path.sys, "platform", "linux")
    with pytest.raises(GreenwareError) as refused:
        studio_path()
    error = refused.value
    assert error.code == "ENGINE_NOT_FOUND", error
    assert "Windows and macOS" in error.message and "this system" in error.message, error.message
    assert not error.next.startswith("install Roblox Studio"), error.next
    assert "GREENWARE_ROBLOX" in error.next and '{"roblox": "<that path>"} in engines.local.json' in error.next
    assert "check and measure still verify the bundle" in error.next, error.next
    # An explicit setting is still honoured on any system: the variable, then the file's entry.
    program = Path(sys.executable)
    monkeypatch.setenv("GREENWARE_ROBLOX", str(program))
    assert studio_path() == program.resolve()
    monkeypatch.delenv("GREENWARE_ROBLOX")
    (no_engines / "engines.local.json").write_text(json.dumps({"roblox": program.as_posix()}), encoding="utf-8")
    assert studio_path() == program.resolve()


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_studio_where_it_runs_still_advises_the_install(no_engines, tmp_path, monkeypatch, platform):
    from greenware.errors import GreenwareError
    from greenware.matrix import engines, locations  # noqa: F401 - import numpy before patching sys.platform
    from greenware.ops import roblox_studio_path
    from greenware.ops.roblox_studio_path import studio_path

    fake_home = tmp_path / "empty-home"
    fake_home.mkdir()
    _set_home(monkeypatch, fake_home)
    monkeypatch.setattr(roblox_studio_path, "_windows_studio", lambda: None)
    real_exec = locations.executable
    monkeypatch.setattr(locations, "executable",
                        lambda p, **kw: False if p.as_posix().startswith("/Applications/") else real_exec(p, **kw))
    monkeypatch.setattr(roblox_studio_path.sys, "platform", platform)
    with pytest.raises(GreenwareError) as refused:
        studio_path()
    assert refused.value.message == "could not locate the current Roblox Studio editor", refused.value
    assert refused.value.next.startswith("install Roblox Studio, or set the environment variable GREENWARE_ROBLOX")


def test_studio_on_darwin_checks_applications_then_user_applications_and_handles_missing_home(
        no_engines, tmp_path, monkeypatch):
    from greenware.errors import GreenwareError
    from greenware.matrix import engines, locations  # noqa: F401
    from greenware.ops import roblox_studio_path
    from greenware.ops.roblox_studio_path import studio_path

    fake_home = tmp_path / "mac-home"
    user_studio = _program(fake_home / "Applications" / "RobloxStudio.app" / "Contents" / "MacOS" / "RobloxStudio")
    _set_home(monkeypatch, fake_home)
    monkeypatch.setattr(roblox_studio_path.sys, "platform", "darwin")
    seen = []
    real_exec = locations.executable

    def track_exec(p: Path, **kw) -> bool:
        seen.append(p.as_posix())
        if p.as_posix().startswith("/Applications/"):
            return False
        return real_exec(p, **kw)

    monkeypatch.setattr(locations, "executable", track_exec)
    assert studio_path() == user_studio.resolve()
    assert seen == [
        "/Applications/RobloxStudio.app/Contents/MacOS/RobloxStudio",
        user_studio.as_posix(),
    ]

    # When HOME cannot be resolved, /Applications is still checked and no RuntimeError escapes.
    seen.clear()
    monkeypatch.setattr(Path, "expanduser", lambda self: (_ for _ in ()).throw(RuntimeError("no home")))
    with pytest.raises(GreenwareError) as refused:
        studio_path()
    assert refused.value.code == "ENGINE_NOT_FOUND"
    assert seen == ["/Applications/RobloxStudio.app/Contents/MacOS/RobloxStudio"]

    # An explicit ~ env var with unresolvable HOME raises a clean GreenwareError.
    monkeypatch.setenv("GREENWARE_ROBLOX", "~/Applications/RobloxStudio.app/Contents/MacOS/RobloxStudio")
    with pytest.raises(GreenwareError) as bad_home:
        studio_path()
    assert bad_home.value.code == "ENGINE_NOT_FOUND" and "HOME" in bad_home.value.next


def test_an_app_bundle_is_named_by_the_program_inside_and_the_step_works(no_engines, monkeypatch):
    from greenware.errors import GreenwareError
    from greenware.matrix.engines import engine_path

    # The bundle check is the same on every host; on Windows the inner program also needs no .exe as on a Mac.
    monkeypatch.setattr(sys, "platform", "darwin")
    bundle = no_engines / "Blender.app"
    inner = _program(bundle / "Contents" / "MacOS" / "Blender")
    (bundle / "Contents" / "MacOS" / ".DS_Store").write_bytes(b"")
    monkeypatch.setenv("GREENWARE_BLENDER", str(bundle))
    with pytest.raises(GreenwareError) as refused:
        engine_path("blender")
    message = refused.value.message
    assert refused.value.code == "ENGINE_NOT_FOUND", refused.value
    assert message.endswith("that is a macOS app bundle, not a program: give the program inside it, "
                            "Blender.app/Contents/MacOS/Blender"), message
    # Also when configured through engines.local.json.
    monkeypatch.delenv("GREENWARE_BLENDER")
    (no_engines / "engines.local.json").write_text(json.dumps({"blender": "Blender.app"}), encoding="utf-8")
    with pytest.raises(GreenwareError) as from_file:
        engine_path("blender")
    assert from_file.value.message.endswith("that is a macOS app bundle, not a program: give the program inside it, "
                                            "Blender.app/Contents/MacOS/Blender"), from_file.value.message
    # Followed word for word, from the folder the message was given in.
    monkeypatch.setenv("GREENWARE_BLENDER", "Blender.app/Contents/MacOS/Blender")
    assert engine_path("blender").resolve() == inner.resolve()


def test_home_app_bundle_tilde_round_trip_and_missing_home_guard(no_engines, tmp_path_factory, monkeypatch):
    from greenware.errors import GreenwareError
    from greenware.matrix.engines import engine_path

    fake_home = tmp_path_factory.mktemp("user-home")
    bundle = fake_home / "Applications" / "Blender.app"
    inner = _program(bundle / "Contents" / "MacOS" / "Blender")
    _set_home(monkeypatch, fake_home)
    monkeypatch.setattr(sys, "platform", "darwin")

    # Pointing at the bundle by full path suggests the ~/... path; following it literally must succeed.
    monkeypatch.setenv("GREENWARE_BLENDER", str(bundle))
    with pytest.raises(GreenwareError) as refused:
        engine_path("blender")
    assert refused.value.message.endswith("give the program inside it, ~/Applications/Blender.app/Contents/MacOS/Blender"), \
        refused.value.message

    # Passing ~/... directly as a bundle also detects the .app bundle.
    monkeypatch.setenv("GREENWARE_BLENDER", "~/Applications/Blender.app")
    with pytest.raises(GreenwareError) as from_tilde:
        engine_path("blender")
    assert from_tilde.value.message.endswith(
        "give the program inside it, ~/Applications/Blender.app/Contents/MacOS/Blender"), from_tilde.value.message

    # Following the suggested ~/... program path works word for word.
    monkeypatch.setenv("GREENWARE_BLENDER", "~/Applications/Blender.app/Contents/MacOS/Blender")
    assert engine_path("blender").resolve() == inner.resolve()

    # Unresolvable HOME turns into a clean GreenwareError instead of RuntimeError.
    monkeypatch.setattr(Path, "expanduser", lambda self: (_ for _ in ()).throw(RuntimeError("no home")))
    with pytest.raises(GreenwareError) as no_home:
        engine_path("blender")
    assert no_home.value.code == "ENGINE_NOT_FOUND" and "HOME" in no_home.value.next


def test_app_bundle_with_spaces_uppercase_suffix_and_info_plist_multi_binary(no_engines, monkeypatch):
    from greenware.errors import GreenwareError
    from greenware.matrix import locations
    from greenware.matrix.engines import engine_path
    from greenware.ops.roblox_studio_path import studio_path

    monkeypatch.setattr(sys, "platform", "darwin")

    # Bundle with spaces in its name and binary name.
    chrome_bundle = no_engines / "Google Chrome.app"
    chrome_bin = _program(chrome_bundle / "Contents" / "MacOS" / "Google Chrome")
    monkeypatch.setenv("GREENWARE_CHROME", str(chrome_bundle))
    with pytest.raises(GreenwareError) as chrome_err:
        engine_path("three")
    assert chrome_err.value.message.endswith(
        "give the program inside it, Google Chrome.app/Contents/MacOS/Google Chrome"), chrome_err.value.message
    monkeypatch.setenv("GREENWARE_CHROME", "Google Chrome.app/Contents/MacOS/Google Chrome")
    assert engine_path("three").resolve() == chrome_bin.resolve()

    # Case-insensitive .APP suffix.
    upper_bundle = no_engines / "Blender.APP"
    _program(upper_bundle / "Contents" / "MacOS" / "Blender")
    monkeypatch.setenv("GREENWARE_BLENDER", str(upper_bundle))
    with pytest.raises(GreenwareError) as upper_err:
        engine_path("blender")
    assert upper_err.value.message.endswith(
        "give the program inside it, Blender.APP/Contents/MacOS/Blender"), upper_err.value.message

    # Multi-binary bundle (like RobloxStudio.app with crash handler) resolved via Contents/Info.plist.
    studio_bundle = no_engines / "RobloxStudio.app"
    studio_bin = _program(studio_bundle / "Contents" / "MacOS" / "RobloxStudio")
    _program(studio_bundle / "Contents" / "MacOS" / "CrashHandler")
    plist = studio_bundle / "Contents" / "Info.plist"
    plist.write_bytes(plistlib.dumps({"CFBundleExecutable": "RobloxStudio"}))
    monkeypatch.setenv("GREENWARE_ROBLOX", str(studio_bundle))
    with pytest.raises(GreenwareError) as studio_err:
        studio_path()
    assert studio_err.value.message == ("GREENWARE_ROBLOX is a macOS app bundle, not a program: give the program "
                                        "inside it, RobloxStudio.app/Contents/MacOS/RobloxStudio"), studio_err.value
    assert locations.app_program(studio_bundle) == studio_bin

    # Malformed or unsafe CFBundleExecutable falls back safely to <program> when multiple binaries exist.
    for payload in (b"not-a-plist", plistlib.dumps({"CFBundleExecutable": "../escape"}),
                    plistlib.dumps({"CFBundleExecutable": "MissingBinary"})):
        plist.write_bytes(payload)
        assert locations.app_program(studio_bundle) == studio_bundle / "Contents" / "MacOS" / "<program>"


def test_an_app_bundle_without_one_program_names_the_folder_to_look_in(no_engines, monkeypatch):
    from greenware.errors import GreenwareError
    from greenware.matrix.engines import engine_path

    (no_engines / "Godot.app").mkdir()
    monkeypatch.setenv("GREENWARE_GODOT", str(no_engines / "Godot.app"))
    with pytest.raises(GreenwareError) as refused:
        engine_path("godot")
    assert refused.value.message.endswith("give the program inside it, Godot.app/Contents/MacOS/<program>"), \
        refused.value.message
    # An ordinary folder is still just a folder.
    monkeypatch.setenv("GREENWARE_GODOT", str(no_engines / "programs"))
    with pytest.raises(GreenwareError) as refused:
        engine_path("godot")
    assert refused.value.message.endswith("is set to programs, and that is a folder, not a program")


def test_studios_app_bundle_is_named_by_its_program(no_engines, monkeypatch):
    from greenware.errors import GreenwareError
    from greenware.ops.roblox_studio_path import studio_path

    bundle = no_engines / "RobloxStudio.app"
    _program(bundle / "Contents" / "MacOS" / "RobloxStudio")
    monkeypatch.setenv("GREENWARE_ROBLOX", str(bundle))
    with pytest.raises(GreenwareError) as refused:
        studio_path()
    assert refused.value.message == ("GREENWARE_ROBLOX is a macOS app bundle, not a program: give the program "
                                     "inside it, RobloxStudio.app/Contents/MacOS/RobloxStudio"), refused.value
    monkeypatch.delenv("GREENWARE_ROBLOX")
    (no_engines / "engines.local.json").write_text(json.dumps({"roblox": "RobloxStudio.app"}), encoding="utf-8")
    with pytest.raises(GreenwareError) as from_file:
        studio_path()
    assert from_file.value.message == ("the roblox entry in engines.local.json is a macOS app bundle, not a program: "
                                       "give the program inside it, RobloxStudio.app/Contents/MacOS/RobloxStudio"), \
        from_file.value.message


def test_darwin_usual_paths_cover_user_and_system_apps_and_deduplicate_unreal(tmp_path, monkeypatch):
    from greenware.matrix import locations

    monkeypatch.setattr(locations.sys, "platform", "darwin")
    fake_home = tmp_path / "mac-home"
    fake_home.mkdir()
    _set_home(monkeypatch, fake_home)

    roblox_paths = [p.as_posix() for p in locations._usual("roblox")]
    assert roblox_paths == [
        "/Applications/RobloxStudio.app/Contents/MacOS/RobloxStudio",
        (fake_home / "Applications/RobloxStudio.app/Contents/MacOS/RobloxStudio").as_posix(),
    ]

    # Unreal under /Users/Shared/Epic Games is yielded once (newest first), not duplicated per Applications base.
    epic = tmp_path / "Epic Games"
    old_ue = _program(epic / "UE_5.4/Engine/Binaries/Mac/UnrealEditor-Cmd")
    new_ue = _program(epic / "UE_5.5/Engine/Binaries/Mac/UnrealEditor-Cmd")
    real_path = locations.Path
    monkeypatch.setattr(locations, "Path",
                        lambda *a: epic if a == ("/Users/Shared/Epic Games",) else real_path(*a))
    monkeypatch.setenv("PATH", "")
    unreal_paths = list(locations._usual("unreal"))
    assert unreal_paths == [new_ue, old_ue]

    # Unresolvable HOME still yields /Applications without raising RuntimeError.
    monkeypatch.setattr(locations, "Path", real_path)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: (_ for _ in ()).throw(RuntimeError("no home"))))
    assert [p.as_posix() for p in locations._usual("roblox")] == [
        "/Applications/RobloxStudio.app/Contents/MacOS/RobloxStudio"
    ]


def test_damaged_app_metadata_falls_back_to_the_unique_executable(tmp_path, monkeypatch):
    from greenware.matrix import locations

    bundle = tmp_path / "App.app"
    executable = _program(bundle / "Contents" / "MacOS" / "Editor")
    note = executable.with_name("Readme")
    note.write_bytes(b"not an executable")
    # Make the distinction on Windows too, where X_OK accepts every file.
    access = locations.os.access
    monkeypatch.setattr(locations.os, "access", lambda p, mode: p != note and access(p, mode))
    (bundle / "Contents" / "Info.plist").write_bytes(b'<?xml version="1.0"?><plist><dict>')
    assert locations.app_program(bundle) == executable


def test_missing_home_does_not_hide_system_installations_or_their_paths(tmp_path, monkeypatch):
    from greenware.matrix import engines, locations

    def no_home(cls):
        raise RuntimeError("no home")

    program = _program(tmp_path / "system" / "blender")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    monkeypatch.setattr(Path, "home", classmethod(no_home))
    monkeypatch.setattr(locations, "installed", lambda name, root: program if name == "blender" else None)
    assert locations.inventory(workspace) == {"blender": program.as_posix()}
    assert engines._shown(program) == program.resolve().as_posix()
