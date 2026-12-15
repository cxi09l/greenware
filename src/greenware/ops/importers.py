"""Write the project helpers for six local targets or static s&box model sources."""
from io import BytesIO
from pathlib import Path, PurePosixPath
from uuid import NAMESPACE_URL, uuid5
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from pydantic import BaseModel, Field

from greenware.bundle.storage import path_lock
from greenware.errors import GreenwareError
from greenware.matrix.engines import importers_root
from greenware.ops.paths import shown
from greenware.ops.table import operation
from greenware.unreal_probe import NAME, PACKAGE, SOURCE


class SboxExport(BaseModel):
    asset: str
    bundle_generation: str
    model: str
    manifest: str
    triangles: list[int]
    skipped: list[str]
    preserved: list[str]


class ImportersResult(BaseModel):
    blender: str | None = Field(default=None, exclude_if=lambda value: value is None)
    unreal: str | None = Field(default=None, exclude_if=lambda value: value is None)
    unreal_probe: str | None = Field(default=None, exclude_if=lambda value: value is None)
    godot: str | None = Field(default=None, exclude_if=lambda value: value is None)
    unity: str | None = Field(default=None, exclude_if=lambda value: value is None)
    three: str | None = Field(default=None, exclude_if=lambda value: value is None)
    roblox: str | None = Field(default=None, exclude_if=lambda value: value is None)
    sbox: SboxExport | None = Field(default=None, exclude_if=lambda value: value is None)

    def text(self):
        if self.sbox:
            result = self.sbox
            lines = [f"s&box model source  {result.model}", f"Manifest  {result.manifest}",
                     "Triangles per level  " + ", ".join(map(str, result.triangles))]
            if result.skipped:
                lines.append("Skipped  " + ", ".join(result.skipped))
            if result.preserved:
                lines.append("Kept local files  " + ", ".join(result.preserved))
            return "\n".join(lines)
        pair = f"Blender add-on  {self.blender}\nUnreal Python package  {self.unreal}"
        if self.unreal_probe is None:
            return pair
        return "\n".join((
            pair,
            f"Unreal skin probe source  {self.unreal_probe}",
            f"Godot add-on  {self.godot}",
            f"Unity package  {self.unity}",
            f"three.js package  {self.three}",
            f"Roblox Studio capture helpers  {self.roblox}",
        ))


PROJECTS = {
    "blender": Path("greenware-blender.zip"),
    "unreal": Path("greenware-unreal/greenware_unreal"),
    "unreal_probe": Path("greenware-unreal") / NAME,
    "godot": Path("greenware-godot/addons/greenware"),
    "unity": Path("greenware-unity"),
    "three": Path("greenware-three"),
    "roblox": Path("greenware-roblox"),
}


def _project_files(source: Path, *, all_helpers: bool):
    # The snapshot lists reviewed files. An editable checkout or override can also
    # hold build products, caches and local project files that must stay private.
    with ZipFile(Path(__file__).parents[1] / "engine-resources.zip") as snapshot:
        paths = [PurePosixPath(name).relative_to("importers") for name in snapshot.namelist()
                 if name.startswith("importers/greenware-")]
        notices = {name: snapshot.read(name) for name in ("LICENSE", "NOTICE")}
    files = {}
    for key, folder in PROJECTS.items():
        if key == "blender" or (not all_helpers and key != "unreal"):
            continue
        for name, text in notices.items():
            if key == "unity":
                name += ".md"
                guid = uuid5(NAMESPACE_URL, "https://greenware.dev/greenware-unity/" + name).hex
                files[folder / (name + ".meta")] = (
                    f"fileFormatVersion: 2\nguid: {guid}\nTextScriptImporter:\n"
                    "  externalObjects: {}\n  userData:\n  assetBundleName:\n  assetBundleVariant:\n"
                ).encode()
            files[folder / name] = text
    memory = BytesIO()
    with ZipFile(memory, "w") as addon:
        for path in paths:
            if not all_helpers and path.parts[:2] not in {
                ("greenware-blender", "greenware_blender"), ("greenware-unreal", "greenware_unreal"),
            }:
                continue
            # Engine harnesses run from the installed package. Studio's asymmetric
            # frame verification also needs the source checkout's test program.
            if path.name in {"receipt.gd", "receipt.html", "receipt.py", "update_placed.py", "verify.py"}:
                continue
            location = source / path
            if not location.resolve().is_relative_to(source.resolve()) or not location.is_file():
                raise GreenwareError("NO_IMPORTERS", f"Missing importer source {shown(location)}",
                                     "point GREENWARE_IMPORTERS at a complete checkout or unset it")
            data = location.read_bytes()
            if path.parts[:2] == ("greenware-blender", "greenware_blender"):
                info = ZipInfo(path.relative_to("greenware-blender").as_posix())
                info.external_attr = 0o100644 << 16
                info.create_system = 3
                addon.writestr(info, data, compress_type=ZIP_DEFLATED)
            else:
                files[Path(path)] = data
    files[PROJECTS["blender"]] = memory.getvalue()
    if all_helpers:
        probe = PROJECTS["unreal_probe"]
        files.update({probe / path: (PACKAGE / path).read_bytes() for path in SOURCE})
    return files


@operation("importers", targets=("blender", "unreal", "sbox"))
def importers(out: str = "out/importers", sbox: str | None = None, all_helpers: bool = False) -> ImportersResult:
    """Use greenware importers --all-helpers for all six targets. Defaults to Blender and Unreal.

    Args:
        out: folder for the project helpers, or the local Assets root for sbox.
        sbox: a verified asset bundle to export as s&box ModelDoc sources only. Keeps edited materials.
        all_helpers: include Godot, Unity, three.js, Roblox Studio and Unreal skin probe source.
    """
    if sbox is not None:
        if all_helpers:
            raise GreenwareError("BAD_ARGUMENT", "An s&box export takes a dedicated Assets folder",
                                 "use --sbox alone and run importers --all-helpers in a separate folder")
        from greenware.ops.sbox import export

        return ImportersResult(sbox=export(sbox, out))
    source, target = importers_root().resolve(), Path(out).expanduser().resolve()
    if any(target.is_relative_to(root) or root.is_relative_to(target) for root in (source, PACKAGE)):
        raise GreenwareError("IMPORTER_CONFLICT", f"Destination {shown(target)} overlaps importer sources",
                             "choose a separate folder for the project helpers")
    created = []
    with path_lock(target, "importers"):
        try:
            files = _project_files(source, all_helpers=all_helpers)
            for path, data in files.items():
                dest = target / path
                if (not dest.resolve().is_relative_to(target)
                        or any(p.exists() and not p.is_dir() for p in dest.parents)
                        or (dest.exists() and (not dest.is_file() or dest.read_bytes() != data))):
                    raise GreenwareError("IMPORTER_CONFLICT", f"Existing path conflicts with {shown(dest)}",
                                         "choose a new output folder or move the conflicting file aside")
            target.mkdir(parents=True, exist_ok=True)
            for path, data in files.items():
                dest = target / path
                if dest.exists():
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as output:
                    created.append(dest)
                    output.write(data)
        except OSError as exc:
            for dest in reversed(created):
                dest.unlink(missing_ok=True)
            raise GreenwareError("IMPORTER_WRITE_FAILED", f"Could not export importers to {shown(target)}: {exc}",
                                 "choose a writable local output folder and retry") from exc
    names = PROJECTS if all_helpers else ("blender", "unreal")
    return ImportersResult(**{name: shown(target / PROJECTS[name]) for name in names})
