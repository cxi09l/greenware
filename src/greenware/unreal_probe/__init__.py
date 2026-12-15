"""Install a local build of the supplied editor probe into a matching Unreal project."""
from __future__ import annotations

import filecmp
import json
import os
import shutil
import tempfile
from pathlib import Path

NAME = "GreenwareSkinProbe"
PACKAGE = Path(__file__).with_name(NAME)
BUILT = "GREENWARE_UNREAL_PROBE"
SOURCE = (
    Path(NAME + ".uplugin"),
    Path("Source") / NAME / (NAME + ".Build.cs"),
    Path("Source") / NAME / "Private" / (NAME + "Library.cpp"),
    Path("Source") / NAME / "Public" / (NAME + "Library.h"),
)


def install(project: Path, editor: Path, built: Path | None = None) -> Path:
    """Copy the editor module and its source. Existing project files must match."""
    if not project.is_file() or project.suffix.lower() != ".uproject":
        raise ValueError("Select an existing .uproject file")
    platform = editor.parent.name
    manifest = Path("Binaries") / platform / "UnrealEditor.modules"
    if built is None and BUILT in os.environ:
        built = Path(os.environ[BUILT]).expanduser()
        if not built.is_absolute():
            raise ValueError(f"Set {BUILT} to the absolute path of your RunUAT BuildPlugin output.")
    source = built or PACKAGE
    if not (source / manifest).is_file():
        raise ValueError(f"No local skin probe for {platform}. Run greenware importers --all-helpers, build its "
                         f"{NAME} source with RunUAT BuildPlugin and set {BUILT} to the output folder.")
    host = json.loads((editor.parent / "UnrealEditor.modules").read_bytes())
    module = json.loads((source / manifest).read_bytes())
    if not host.get("BuildId") or module.get("BuildId") != host["BuildId"]:
        raise ValueError("Unreal editor and skin probe build IDs differ. Build the supplied source with RunUAT BuildPlugin.")
    binary = Path(module["Modules"][NAME])
    if binary.is_absolute() or binary.drive or len(binary.parts) != 1 or binary == Path(".."):
        raise ValueError("Invalid skin probe module filename")
    if not (source / manifest.parent / binary).is_file():
        raise ValueError(f"No skin probe module {binary} in the selected RunUAT BuildPlugin output.")
    inputs = {path: PACKAGE / path for path in SOURCE}
    inputs.update({manifest: source / manifest, manifest.parent / binary: source / manifest.parent / binary})
    classes = manifest.with_suffix(".uclasses")
    if (source / classes).is_file():
        inputs[classes] = source / classes
    plugins = project.parent / "Plugins"
    plugins.mkdir(exist_ok=True)
    dest = plugins / NAME

    def matches(src, installed):
        if not installed.is_file():
            return False
        if src.suffix in (".modules", ".uclasses", ".uplugin"):
            return json.loads(src.read_bytes()) == json.loads(installed.read_bytes())
        if src.suffix in (".cs", ".cpp", ".h"):
            return src.read_text(encoding="utf-8") == installed.read_text(encoding="utf-8")
        return filecmp.cmp(src, installed, shallow=False)

    def check_existing():
        if not all(matches(src, dest / rel) for rel, src in inputs.items()):
            raise ValueError("The existing GreenwareSkinProbe plugin differs from this package. Check the project copy before upgrading.")
        return dest

    if dest.exists():
        return check_existing()
    with tempfile.TemporaryDirectory(dir=plugins, prefix=".greenware-") as temp:
        stage = Path(temp) / NAME
        for rel, src in inputs.items():
            (stage / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, stage / rel)
        try:
            stage.rename(dest)
        except OSError:
            if dest.exists():
                return check_existing()
            raise
    return dest
