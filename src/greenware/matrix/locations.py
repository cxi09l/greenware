"""Find local editor programs without launching them or traversing a project."""
from __future__ import annotations

import os
from pathlib import Path
import plistlib
import re
import sys
from xml.parsers.expat import ExpatError


def executable(path: Path, *, explicit_launcher: bool = False) -> bool:
    """Accept Windows launcher scripts only when the operator explicitly names one in the environment."""
    suffixes = (".exe", ".com", ".cmd", ".bat") if explicit_launcher else (".exe", ".com")
    return (path.is_file() and os.access(path, os.X_OK)
            and (sys.platform != "win32" or path.suffix.lower() in suffixes))


def app_program(path: Path) -> Path | None:
    """For a macOS application bundle (a folder named *.app), the program to name instead: CFBundleExecutable from
    Contents/Info.plist when it names an executable file in Contents/MacOS, else the single executable file there,
    else a placeholder there. None for anything that is not such a bundle."""
    if path.suffix.casefold() != ".app" or not path.is_dir():
        return None
    inside = path / "Contents" / "MacOS"
    plist = path / "Contents" / "Info.plist"
    try:
        with plist.open("rb") as stream:
            info = plistlib.load(stream)
    except (OSError, ValueError, TypeError, LookupError, OverflowError, ExpatError, plistlib.InvalidFileException):
        info = None
    if isinstance(info, dict):
        exe = info.get("CFBundleExecutable")
        if (isinstance(exe, str) and exe and Path(exe).name == exe and not exe.startswith(".")
                and "\x00" not in exe and "/" not in exe and "\\" not in exe):
            candidate = inside / exe
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return candidate
    try:
        found = [p for p in inside.iterdir()
                 if p.is_file() and not p.name.startswith(".") and os.access(p, os.X_OK)]
    except OSError:
        found = []
    return found[0] if len(found) == 1 else inside / "<program>"


def workspace():
    from greenware.ops.revisions import workspace_of

    return workspace_of(Path.cwd() / "_")


def _folders(variable, default):
    path = Path(os.environ.get(variable) or default)
    return [path] if path.is_absolute() and not path.as_posix().startswith("//") else []


def _home() -> Path | None:
    try:
        return Path.home()
    except RuntimeError:
        return None


def _user_locations(subpath: str) -> tuple[Path, ...]:
    home = _home()
    return (home / subpath,) if home is not None else ()


def studio_candidates():
    """Keep the workspace inventory and Studio launcher in the same search order."""
    if sys.platform == "win32":
        from greenware.ops.roblox_studio_path import _windows_studio

        path = _windows_studio()
        if path is not None:
            yield path
    elif sys.platform == "darwin":
        program = "Applications/RobloxStudio.app/Contents/MacOS/RobloxStudio"
        yield Path("/") / program
        yield from _user_locations(program)


def _usual(engine):
    """Small, explicit set of local install locations. Within each installation family try newest first."""
    def version(path):
        return tuple(int(x) for x in re.findall(r"\d+", path.as_posix())), path.as_posix().casefold()

    def newest(parent, pattern):
        try:
            yield from sorted(parent.glob(pattern), key=version, reverse=True)
        except OSError:
            pass

    if engine == "roblox":
        yield from studio_candidates()
        return

    if sys.platform == "win32":
        home = _home()
        local = _folders("LOCALAPPDATA", home / "AppData/Local" if home is not None else "")
        program = _folders("ProgramFiles", "C:/Program Files")
        if engine == "blender":
            for base in program:
                yield from newest(base / "Blender Foundation", "Blender */blender.exe")
        elif engine == "three":
            for base in program + _folders("ProgramFiles(x86)", "C:/Program Files (x86)") + local:
                yield base / "Google/Chrome/Application/chrome.exe"
        elif engine == "unity":
            for base in program:
                yield from newest(base / "Unity/Hub/Editor", "*/Editor/Unity.exe")
        elif engine == "unreal":
            for base in program:
                yield from newest(base / "Epic Games", "UE_*/Engine/Binaries/Win64/UnrealEditor-Cmd.exe")
        elif engine == "godot":
            for base in local:
                yield from newest(base / "Microsoft/WinGet/Packages", "GodotEngine.GodotEngine_*/Godot_v*_console.exe")
                yield base / "Microsoft/WinGet/Links/godot.exe"
            for base in program:
                yield base / "Godot/Godot.exe"
    elif sys.platform == "darwin":
        if engine == "unreal":
            yield from newest(Path("/Users/Shared/Epic Games"), "UE_*/Engine/Binaries/Mac/UnrealEditor-Cmd")
        else:
            for base in (Path("/Applications"), *_user_locations("Applications")):
                if engine == "unity":
                    yield from newest(base / "Unity/Hub/Editor", "*/Unity.app/Contents/MacOS/Unity")
                else:
                    yield base / {"blender": "Blender.app/Contents/MacOS/Blender",
                                  "three": "Google Chrome.app/Contents/MacOS/Google Chrome",
                                  "godot": "Godot.app/Contents/MacOS/Godot"}[engine]
    else:
        if engine == "unity":
            for base in (*_user_locations("Unity/Hub/Editor"), Path("/opt/Unity/Hub/Editor")):
                yield from newest(base, "*/Editor/Unity")
        elif engine == "unreal":
            yield from newest(Path("/opt"), "UnrealEngine*/Engine/Binaries/Linux/UnrealEditor")
        elif engine == "blender":
            for base in (Path("/opt"), *_user_locations("opt/greenware-tools")):
                yield from newest(base, "blender-*/blender")
        elif engine == "godot":
            for base in _user_locations("opt/greenware-tools"):
                yield from newest(base, "Godot_v*-stable_linux.x86_64")

    commands = {"three": ("chrome", "google-chrome-stable", "google-chrome", "chromium", "chromium-browser"),
                "blender": ("blender",), "unity": ("Unity", "unity-editor"),
                "unreal": ("UnrealEditor-Cmd", "UnrealEditor"), "godot": ("godot", "godot4")}
    for item in os.get_exec_path():
        parent = Path(item)
        if not item or not parent.is_absolute() or parent.as_posix().startswith("//"):
            continue
        for name in commands[engine]:
            yield parent / (name + ".exe" if sys.platform == "win32" else name)


def installed(engine: str, *, root: Path | None = None) -> Path | None:
    """Return an executable under an installation directory or on PATH, never one supplied by the workspace."""
    try:
        for path in _usual(engine):
            try:
                if not path.is_absolute() or path.as_posix().startswith("//"):
                    continue
                if not path.is_file() or not os.access(path, os.X_OK):
                    continue
                actual = path.resolve(strict=True)
                if (root and (actual.is_relative_to(root) or path.is_relative_to(root))) or path.parent == Path.cwd():
                    continue
                return path
            except (OSError, ValueError, RuntimeError):
                continue
    except OSError:
        pass
    return None


def inventory(root: Path) -> dict[str, str]:
    """A portable record of what this machine offered at init. Never execute a path from this record."""
    from greenware.ops.targets import TARGETS

    out = {}
    home = _home()
    for name in TARGETS:
        path = installed(name, root=root)
        if path is not None:
            out[name] = ("~/" + path.relative_to(home).as_posix()
                         if home is not None and path.is_relative_to(home) else path.as_posix())
    return out


def runnable(engines: dict[str, bool], directory: Path | None) -> list[str]:
    """Report local prerequisites. An actual import can still fail, for example if a licence is missing."""
    from greenware.errors import GreenwareError
    from greenware.ops.roblox_studio_path import studio_path
    from greenware.ops.targets import TARGETS
    from importlib.resources import files
    from importlib.util import find_spec

    needed = {"blender": "receipt.py", "three": "receipt.html", "godot": "receipt.gd",
              "unreal": "receipt.py", "unity": "Editor/MatrixReceipt.cs"}
    found = dict(engines)
    try:
        found["three"] = found["three"] and find_spec("playwright.sync_api") is not None
    except (ImportError, ValueError):
        found["three"] = False
    for name, path in needed.items():
        found[name] = bool(found[name] and directory and (directory / ("greenware-" + name) / path).is_file())
    try:
        studio_path()
        found["roblox"] = all(files("greenware.ops").joinpath(f"roblox_{part}.luau").is_file()
                              for part in ("import", "asset", "rays"))
    except (GreenwareError, OSError):
        found["roblox"] = False
    return [name for name in TARGETS if found[name]]
