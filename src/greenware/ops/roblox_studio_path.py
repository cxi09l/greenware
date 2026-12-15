"""Locate the native Roblox Studio editor for a local preview."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from greenware.errors import GreenwareError


def _windows_studio() -> Path | None:
    import winreg

    registration = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\roblox-studio"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, registration) as key:
                directory, kind = winreg.QueryValueEx(key, "InstallLocation")
        except OSError:
            continue
        if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and directory:
            editor = Path(os.path.expandvars(directory)) / "RobloxStudioBeta.exe"
            if editor.is_file():
                return editor

    local = os.environ.get("LOCALAPPDATA")
    if local:
        versions = Path(local) / "Roblox" / "Versions"
        editors = [p for p in versions.glob("version-*/RobloxStudioBeta.exe") if p.is_file()]
        if len(editors) == 1:
            return editors[0]
    return None


def studio_path() -> Path:
    """Return the configured or installed Studio executable, or raise ENGINE_NOT_FOUND. Read as the five matrix engines
    are (matrix/engines.py): an empty variable counts as unset, a value in the file that is no text is BAD_ENGINE_FILE,
    and a folder is called a folder."""
    from greenware.matrix.locations import app_program, executable, studio_candidates

    if os.environ.get("GREENWARE_ROBLOX"):
        source = "GREENWARE_ROBLOX"
        value = os.environ[source]
    else:
        from greenware.matrix.engines import _local_config

        source = "the roblox entry in engines.local.json"
        try:
            config = _local_config("roblox")  # a file that is no JSON object is refused there, as BAD_ENGINE_FILE
        except OSError as exc:
            raise GreenwareError("ENGINE_NOT_FOUND", f"Studio could not read engines.local.json: {exc.strerror}",
                                 "make the file readable, or set GREENWARE_ROBLOX") from exc
        if "roblox" not in config:
            if sys.platform not in ("win32", "darwin"):
                # Studio is made for Windows and macOS only: advising an install here would send the author nowhere.
                raise GreenwareError("ENGINE_NOT_FOUND", "Roblox Studio runs only on Windows and macOS, not on this system",
                                     "run the Studio step on Windows or macOS. If automatic detection fails, "
                                     f"{_SET_IT}. Without Studio, check and measure "
                                     "still verify the bundle; say in your delivery that Studio was not run")
            for editor in studio_candidates():
                if executable(editor):
                    return editor.resolve()
            raise GreenwareError("ENGINE_NOT_FOUND", "could not locate the current Roblox Studio editor",
                                 f"install Roblox Studio, or {_SET_IT}")
        value = config["roblox"]
        if not isinstance(value, str):
            raise GreenwareError("BAD_ENGINE_FILE", f'engines.local.json gives "roblox" as {value!r}, which is not a path',
                                 'write the path in double quotes, as {"roblox": "<path>"}; in the path, write each '
                                 'backslash doubled or use forward slashes')

    editor = None
    if value:
        try:
            editor = Path(value).expanduser()
        except RuntimeError:
            raise GreenwareError("ENGINE_NOT_FOUND",
                                 f"{source} uses ~ and cannot be expanded without a home folder",
                                 f"set {source} to the full path of Roblox Studio's program without ~, "
                                 "or set HOME") from None
    if editor is not None and executable(editor):
        return editor.resolve()
    what = "is a folder, not a program" if editor is not None and editor.is_dir() else "does not point to an executable file"
    inside = None if editor is None else app_program(editor)
    if inside is not None:
        from greenware.matrix.engines import _shown

        what = f"is a macOS app bundle, not a program: give the program inside it, {_shown(inside.parent)}/{inside.name}"
    unset = (" While GREENWARE_ROBLOX is set, engines.local.json is not read for roblox: correct the variable, or "
             "unset it to use the file" if source == "GREENWARE_ROBLOX" else "")
    raise GreenwareError("ENGINE_NOT_FOUND", f"{source} {what}", f"{_SET_IT}.{unset}")


# The five matrix engines' words (matrix/engines.py), for Studio: the variable and the file entry it reads.
_SET_IT = ("set the environment variable GREENWARE_ROBLOX to the full path of Roblox Studio's program, or write "
           '{"roblox": "<that path>"} in engines.local.json in the folder you run from, with forward slashes in the '
           "path or each backslash doubled")
