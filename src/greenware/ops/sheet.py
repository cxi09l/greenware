"""Draw review pictures from a verified generation of the bundle."""

from __future__ import annotations

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import BaseModel, Field, PrivateAttr

from greenware.ops.table import operation


class PictureResult(BaseModel):
    pictures: list[str]
    device: dict[str, str]
    clay: bool = Field(default=False, exclude_if=lambda v: not v,
                       description="true for a matte gray preview. Cutouts and glass are solid.")
    _image_bytes: tuple[bytes, ...] = PrivateAttr(default=())


class SheetResult(PictureResult):
    asset: str
    bundle_generation: str
    tiles: list[dict]
    notes: list[str] = Field(default_factory=list, exclude_if=lambda v: not v,
                             description="what the sheet cannot show: a far level that calibration left out, and why")

    def text(self):
        look = "   clay" if self.clay else ""
        return f"{self.asset}{look}   {self.device['name']} ({self.device['backend']})\n" + "\n".join(self.pictures)


def _left_out(scene) -> list[str]:
    """The far level a cover target's calibration left out, and why, from the bundle's parts record (M1-13)."""
    import json

    from greenware.bundle.storage import relative_file

    try:
        record = json.loads(relative_file(scene.path, f"{scene.asset}.parts.json").read_bytes())
    except (OSError, ValueError):
        return []
    stopped = ((record.get("levels") or {}).get("calibrated") or {}).get("stopped")
    return [stopped] if stopped else []


def publish_views(bundle, pictures):
    """Address views by the actual image bytes. Concurrent identical draws can share a directory."""
    from greenware.errors import GreenwareError
    from greenware.ops.paths import shown

    digest = hashlib.sha256()
    for raw in pictures.values():
        digest.update(hashlib.sha256(raw).digest())
    parent = bundle.path.parent / ".greenware-views" / bundle.asset
    folder = parent / digest.hexdigest()
    parent.mkdir(parents=True, exist_ok=True)
    if not folder.exists():
        with TemporaryDirectory(dir=parent) as temp:
            pending = Path(temp) / "view"
            pending.mkdir()
            for name, raw in pictures.items():
                (pending / name).write_bytes(raw)
            try:
                pending.rename(folder)
            except OSError:
                if not folder.is_dir():
                    raise
    for name, raw in pictures.items():
        if not (folder / name).is_file() or (folder / name).read_bytes() != raw:
            raise GreenwareError(
                "VIEW_CONFLICT", "a stored review picture has changed", "move that view folder and retry"
            )
    return [shown(folder / name) for name in pictures]


@operation("sheet", pictures=True, mcp=False)  # over MCP, `picture` draws it
def sheet(
    bundle: str,
    sides: list[str] | None = None,
    distances: list[float] | None = None,
    parts: list[str | int] | None = None,
    values: list[str] | None = None,
    device: str = "auto",
    wind: bool = False,
    clay: bool = False,
) -> SheetResult:
    """Draw the review sheet, false-colour values and wind frames from a bundle.

    Args:
        bundle: the folder build wrote.
        sides: front, right, back, left, top or bottom, in display order.
        distances: viewing distances in metres, using the 1080-line camera.
        parts: group names or part numbers.
        values: named values for the false-colour sheet.
        device: auto prefers hardware, retries an interrupted draw once, then requests software. gpu requires
            hardware. cpu requires software. The result reports the device and any recovery reason.
        wind: return just the reference wind strip.
        clay: draw all surfaces in opaque matte gray without texture, vertex paint or glow. Omits the values sheet.
    """
    from greenware.bundle.read import read_bundle
    from greenware.view.sheets import review

    if clay and values is not None:
        from greenware.errors import GreenwareError

        raise GreenwareError("BAD_ARGUMENT", "clay hides the false-colour values",
                             "leave out clay to inspect values, or omit values for the gray preview")
    scene = read_bundle(bundle, looking=True)
    info, tiles, pictures = review(
        scene, sides=sides, distances=distances, parts=parts, values=values, device=device, wind_only=wind, clay=clay
    )
    result = SheetResult(
        asset=scene.asset,
        bundle_generation=scene.generation,
        clay=clay,
        tiles=tiles,
        notes=_left_out(scene),
        pictures=publish_views(scene, pictures),
        device=info,
    )
    result._image_bytes = tuple(pictures.values())
    return result
