"""The five targets: where each is, and how its frame relates to the program's.

Engine paths come from GREENWARE_<ENGINE> environment variables, engines.local.json in the folder run
from or the workspace root, then local installations in a workspace. The importers live in importers/ or wherever
GREENWARE_IMPORTERS points.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from greenware.errors import GreenwareError
from greenware.matrix import locations

ENGINES = ("unreal", "unity", "godot", "blender", "three")
REPO = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Frame:
    """engine = scale * (axes @ program). axes is a signed permutation."""

    name: str
    axes: np.ndarray
    scale: float

    def to_program(self, v) -> np.ndarray:
        return (np.asarray(v, dtype=np.float64) / self.scale) @ self.axes

    def bounds_to_program(self, lo, hi) -> tuple[np.ndarray, np.ndarray]:
        a, b = self.to_program(lo), self.to_program(hi)
        return np.minimum(a, b), np.maximum(a, b)


_GLTF = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=np.float64)
FRAMES = {
    # Blender: Z up, metres; its glTF convention takes glTF (x, y, z) to (x, -z, y), the program frame.
    "blender": Frame("blender, metres, Z up", np.eye(3), 1.0),
    # three.js and Godot: glTF's own frame, metres, Y up.
    "three": Frame("three.js, metres, Y up", _GLTF, 1.0),
    "godot": Frame("Godot, metres, Y up", _GLTF, 1.0),
    # Unity through glTFast: X reflected once into Unity's left-handed frame.
    "unity": Frame("Unity, metres, Y up, left-handed", np.array([[-1, 0, 0], [0, 0, 1], [0, -1, 0]], float), 1.0),
    # Unreal: centimetres, Z up, left-handed; glTF (x, y, z) m becomes (100x, 100z, 100y) cm.
    "unreal": Frame("Unreal, centimetres, Z up, left-handed", np.array([[1, 0, 0], [0, -1, 0], [0, 0, 1]], float), 100.0),
}


_SLASHES = 'write each backslash doubled ("C:\\\\Tools\\\\godot.exe") or use forward slashes ("C:/Tools/godot.exe")'


def _local_config(key: str = "godot") -> dict:
    """The engines.local.json in the folder run from, then its workspace (or standalone checkout).
    A file that cannot be read as a
    JSON object of paths is refused with the line at fault: a Windows path pasted as it is shown is the common case.
    `key` is the entry the refusal's example shows: Roblox Studio's reader names its own."""
    program = "RobloxStudioBeta.exe" if key == "roblox" else "godot.exe"
    slashes = _SLASHES.replace("godot.exe", program)
    root = locations.workspace()
    for base in dict.fromkeys((Path.cwd(), root or REPO)):
        p = base / "engines.local.json"
        if not p.is_file():
            continue
        where = _shown(p)
        try:
            config = json.loads(p.read_text(encoding="utf-8-sig"))
        except OSError as exc:
            raise GreenwareError("BAD_ENGINE_FILE", f"cannot read {where}: {exc.strerror}",
                                 f'make {where} readable or set the engine environment variable') from None
        except UnicodeDecodeError:
            raise GreenwareError("BAD_ENGINE_FILE", f"{where} is not UTF-8 text",
                                 f'save it as UTF-8 text, as {{"{key}": "C:/Tools/{program}"}}') from None
        except json.JSONDecodeError as e:
            raise GreenwareError("BAD_ENGINE_FILE", f"{where} is not valid JSON at line {e.lineno}, column {e.colno}: "
                                 f"{e.msg[0].lower()}{e.msg[1:]}",
                                 f'write it as {{"{key}": "<path>"}}, one entry for each engine; in each path, {slashes}'
                                 if "escape" in e.msg else
                                 f'write it as {{"{key}": "<path>", "blender": "<path>"}}, with each path in double '
                                 f'quotes; in each path, {slashes}') from None
        if not isinstance(config, dict):
            raise GreenwareError("BAD_ENGINE_FILE", f"{where} must hold one JSON object of engine names and paths",
                                 f'write it as {{"{key}": "<path>", "blender": "<path>"}}; in each path, {slashes}')
        if key not in config and root:
            continue
        value = config.get(key)
        if isinstance(value, str) and value and not Path(value).is_absolute():
            # An inherited setting belongs to its file. A file of the same name beside a program
            # must never take its place when an author runs a command inside programs/.
            try:
                config[key] = str(base / Path(value).expanduser())
            except RuntimeError:
                raise GreenwareError("BAD_ENGINE_FILE", f"cannot expand {key}'s path in {where}",
                                     f"write the absolute path of {key}'s program") from None
        return config
    return {}


def _shown(p: Path) -> str:
    """A path for a message: relative to the folder run from, else from the home folder as ~, else in full."""
    from greenware.ops.paths import shown

    text = shown(p)
    try:
        return "~/" + Path(text).relative_to(Path.home().resolve()).as_posix() if Path(text).is_absolute() else text
    except (ValueError, RuntimeError):
        return text


def unknown_engine(engine: str) -> GreenwareError:
    """The one refusal of a name that is no engine, wherever it is asked for."""
    return GreenwareError("UNKNOWN_ENGINE", f"no engine called {engine}", f"name one or more of {', '.join(ENGINES)}")


def engine_path(engine: str) -> Path:
    if engine not in ENGINES:
        raise unknown_engine(engine)
    # three.js runs in Chrome, so its program is Chrome's.
    variable = "GREENWARE_CHROME" if engine == "three" else f"GREENWARE_{engine.upper()}"
    key = "chrome" if engine == "three" else engine
    # A set variable is used before the file, also when it names nothing: tests and the Linux test machine rely on that to hide an
    # engine. So the refusal says which of the two was tried, and that the file is not read meanwhile.
    set_to = os.environ.get(variable)
    config = {} if set_to else _local_config(key)
    if not set_to and key not in config:
        root = locations.workspace()
        if root is not None:
            found = locations.installed(engine, root=root)
            if found is not None:
                return found
    value = set_to or config.get(key)
    if not isinstance(value, (str, type(None))):
        raise GreenwareError("BAD_ENGINE_FILE", f'engines.local.json gives "{key}" as {value!r}, which is not a path',
                             f'write the path in double quotes, as {{"{key}": "<path>"}}; in the path, {_SLASHES}')
    what = "Chrome's program (three.js runs in it)" if engine == "three" else f"{engine}'s program"
    path = None
    if value:
        try:
            path = Path(value).expanduser()
        except RuntimeError:
            raise GreenwareError(
                "ENGINE_NOT_FOUND",
                f"{engine} is not set up on this machine: {variable} is set to {value}, and ~ cannot be expanded "
                "without a home folder",
                f"set the environment variable {variable} to the full path of {what} without ~, or set HOME") from None
    if path is None or not locations.executable(path, explicit_launcher=bool(set_to)):
        tried = unset = ""
        if path is not None:
            missing = "that is a folder, not a program" if path.is_dir() else "that file does not exist"
            if path.is_file():
                missing = "that file is not an executable program"
            inside = locations.app_program(path)
            if inside is not None:
                missing = ("that is a macOS app bundle, not a program: give the program inside it, "
                           f"{_shown(inside.parent)}/{inside.name}")
        if set_to:
            tried = f": {variable} is set to {_shown(path)}, and {missing}"
            unset = (f"While {variable} is set, engines.local.json is not read for {engine}: correct the variable, or "
                     "unset it to use the file. ")
        elif path is not None:
            tried = f': engines.local.json gives "{key}" as {_shown(path)}, and {missing}'
        raise GreenwareError(
            "ENGINE_NOT_FOUND", f"{engine} is not set up on this machine{tried}",
            f"set the environment variable {variable} to the full path of {what}, or write "
            f'{{"{key}": "<that path>"}} in engines.local.json in the folder you run from, with forward slashes in the '
            f"path or each backslash doubled. {unset}Without an engine, "
            "check and measure still verify the bundle; say in your delivery that the engine was not run")
    return path


def _local_importers() -> Path | None:
    override = os.environ.get("GREENWARE_IMPORTERS")
    if override is not None:
        return Path(override)
    if (REPO / "src/greenware/matrix/engines.py").resolve() == Path(__file__).resolve():
        return REPO / "importers"
    return None


def importer_capabilities(engines: dict[str, bool]) -> tuple[bool, list[str]]:
    """Inspect the installed archive without creating a temporary directory."""
    import zipfile
    from greenware import engine_resources

    def inspect(root):
        available = (root / "shared").is_dir()
        return available, locations.runnable(engines, root if available else None)

    root = _local_importers()
    if root is not None:
        return inspect(root)
    archive = Path(engine_resources.__file__).with_name("engine-resources.zip")
    try:
        with zipfile.ZipFile(archive) as data:
            return inspect(zipfile.Path(data) / "importers")
    except (OSError, zipfile.BadZipFile):
        return False, locations.runnable(engines, None)


def importers_root() -> Path:
    from greenware.engine_resources import packaged_root

    root = _local_importers()
    if root is None:
        root = packaged_root() / "importers"
    if not (root / "shared").is_dir():
        raise GreenwareError(
            "NO_IMPORTERS", "the selected Greenware importer directory is incomplete",
            "set the environment variable GREENWARE_IMPORTERS to the importers folder of a Greenware checkout, "
            "or unset it to use the importers bundled in the wheel. An editable install uses its checkout's importers")
    return root
