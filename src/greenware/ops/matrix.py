"""`matrix`: import a bundle into each engine, headless, read it back into a receipt, and compare."""
from __future__ import annotations

import contextvars
import hashlib
import json

from pydantic import BaseModel, Field, PrivateAttr

from greenware.ops.table import operation


class EngineReport(BaseModel):
    engine: str
    ok: bool
    engine_version: str = ""
    importer: str = ""
    frame: str = ""
    receipt: str = ""
    picture: str = ""
    renderer: str = ""
    skipped: list[str] = Field(default_factory=list)
    mismatches: list[str] = Field(default_factory=list)
    checks: dict = Field(default_factory=dict, description="measured: corners matched, facing, part bounds")
    files_sha256: dict[str, str] = Field(
        default_factory=dict,
        description="the SHA-256 of this request's own receipt and picture (and three.js's plain picture), taken "
                    "before the bundle's lock was freed: a later request on the same bundle replaces the files at "
                    "these paths, and the digests tell whether a file there is still this request's")
    loaded: list[dict] = Field(
        default_factory=list,
        description="what the engine vouches for, from inside the engine: each GLB file it loaded, with the SHA-256 "
                    "and byte length it found, and whether they are the bundle's own file's. Everything else in "
                    "the receipt is read from the engine, but bundle_generation is Greenware's, written after")
    error: dict | None = None
    timing_s: float = 0.0


class MatrixResult(BaseModel):
    bundle_generation: str
    asset: str
    bundle: str
    ok: bool
    engines: list[EngineReport]
    separate_targets: dict[str, str] = Field(default_factory=dict, exclude_if=lambda value: not value,
                                             description="Declared targets outside the default comparison and how to check them")
    sheet: str = Field(default="", description="every engine's picture side by side, when more than one ran")
    sheet_sha256: str = Field(default="", description="the SHA-256 of this request's own sheet")
    sheet_error: str | None = Field(default=None, exclude_if=lambda value: value is None)
    _image_bytes: tuple[bytes | None, ...] = PrivateAttr(default=())

    @property
    def pictures(self) -> list[str]:
        """What MCP sends as images: the contact sheet, or the available individual pictures."""
        return [self.sheet] if self.sheet else [e.picture for e in self.engines if e.picture]

    def text(self) -> str:
        lines = [f"{self.asset:<10} matrix {'passed' if self.ok else 'FAILED'}   bundle {self.bundle}/"]
        if self.separate_targets:
            lines.append("This result covers only " + ", ".join(e.engine for e in self.engines) + ".")
            lines += [f"{name:<10} not checked here. {advice}" for name, advice in self.separate_targets.items()]
        for e in self.engines:
            state = "ok" if e.ok else "FAILED"
            if e.checks.get("sampling_recheck", {}).get("qualified"):
                state = "ok (1024 px)"
            lines.append(f"{e.engine:<10} {state:<7} {e.engine_version}  {e.picture}")
            if e.error:
                lines.append(f"{'':<10} {e.error['code']}: {e.error['message']}")
                if e.error.get("next"):
                    lines.append(f"{'':<10} next: {e.error['next']}")
            lines += [f"{'':<10} {m}" for m in e.mismatches]
            if detail := e.checks.get("sampling_recheck"):
                lines.append(f"{'':<10} {detail['message']}")
                lines += [f"{'':<10} 256 px: {fault}" for fault in detail.get("original_mismatches", [])]
            if plastic := e.checks.get("smooth_plastic"):
                lines.append(f"           {plastic['message']}")
                lines += [f"           Original: {fault}" for fault in plastic["original_mismatches"]]
            if e.engine == "roblox" and e.checks.get("loaded_plan_sha256"):
                lines.append(f"{'':<10} Studio loaded the verified asset plan {e.checks['loaded_plan_sha256'][:12]}")
                lines.append(f"{'':<10} {e.renderer}. Editor viewport shading is unverified.")
                lines.append(f"{'':<10} omitted: {', '.join(e.skipped)}")
            if placed := e.checks.get("placements"):
                lines.append(f"{'':<10} {placed['count']} placements of {placed['assets']} distinct assets, "
                             f"{placed['triangles']:,} triangles, {placed['rigs']} skeletons")
            for slot, light in sorted((e.checks.get("materials") or {}).get("glow", {}).items()):
                if "glow_strength" in light:
                    strength = light["glow_strength"]
                    shown = "unobservable on black" if strength is None else f"{strength:.6g}"
                    source = light.get("read_as", "linear colour")
                    lines.append(f"{'':<10} {slot} glow {source} {light.get('glow', light.get('emission'))}, "
                                 f"strength {shown}")
            # Settings the engine could not read were not checked: shown, so an importer that reads little is seen.
            for material, fields in sorted((e.checks.get("materials") or {}).get("not_read", {}).items()):
                for field, why in sorted(fields.items()):
                    lines.append(f"{'':<10} not checked: material {material}: {field} not read ({why})")
            # What the deeper comparison measured, in one line (M2-08).
            pictures = e.checks.get("pictures") or {}
            if pictures.get("views"):
                lines += [f"{'':<10} {line}" for line in _pictures_lines(pictures)]
            elif pictures.get("not_compared"):  # never worded as a pass of the picture check
                lines.append(f"{'':<10} not checked: pictures: {pictures['not_compared']}")
            # Names an engine does not report are said so, never shown as equal (M2-08).
            kept = (e.checks.get("names") or {}).get("unused_slots")
            if kept:
                lines.append(f"{'':<10} note: material slot{'s' if len(kept) > 1 else ''} "
                             f"{', '.join(repr(k) for k in kept)} kept from an earlier revision of the asset, drawn by "
                             "nothing now (not compared)")
            unreported = (e.checks.get("names") or {}).get("not_reported") or {}
            if len(unreported) > 1 and len(set(unreported.values())) == 1:
                lines.append(f"{'':<10} not checked: {', '.join(sorted(unreported))}: not reported "
                             f"({next(iter(unreported.values()))})")
            else:
                for kind, why in sorted(unreported.items()):
                    lines.append(f"{'':<10} not checked: {kind}: not reported ({why})")
            if e.loaded:
                own = all(f.get("same_as_bundle") for f in e.loaded)
                files = ", ".join(f"{f['file']} {str(f.get('sha256'))[:12]}" for f in e.loaded)
                lines.append(f"{'':<10} the engine read {files}: "
                             + ("the bundle's own files, by SHA-256" if own else "not all the bundle's own files"))
        if self.sheet:
            lines.append(f"{'sheet':<10} {self.sheet}")
        if self.sheet_error:
            lines.append(f"{'sheet':<10} {self.sheet_error}")
        if any(e.loaded for e in self.engines):
            lines.append("Each GLB reader vouches for the files it loaded. Greenware supplies the bundle generation.")
        return "\n".join(lines)


@operation("matrix", pictures=True)
def matrix(bundle: str, engines: list[str] | None = None, roles: dict[str, str] | None = None) -> MatrixResult:
    """Import and compare a bundle. Receipts and pictures go in `<bundle>/matrix/<engine>/`.
    A build that missed its targets is refused (FAILED_BUNDLE). Inspect `out/<asset>.failed/`.

    Args:
        bundle: the folder from build. For a scene choose three, blender, unreal (static) or godot (keyed) to check placements,
            transforms and shared geometry. For other engines or project roles, give one asset under its assets/.
        engines: unreal, unity, godot, blender, three or roblox (local Studio mesh raycasts).
            Defaults to declared GLB targets. See separate_targets for omissions. Name roblox explicitly. No empty lists.
        roles: the list of materials by role the engines' projects were given, {role name: the material as the
            engine names it}: a listed slot must draw that material. Left out: the GREENWARE_MATRIX_ROLES variable,
            or no list, when every slot draws Greenware's own.
    """
    from pathlib import Path

    from greenware.bundle.read import open_bundle
    from greenware.bundle.storage import bundle_session
    from greenware.matrix.compare import asked_roles, checked_roles
    from greenware.ops import scene_ops

    # Refused before any engine starts: the argument, or else the variable (which a malformed list once reached
    # only after the engines had run).
    roles = checked_roles(roles) if roles is not None else asked_roles()
    if scene := scene_ops.scene_of(Path(bundle)):
        from greenware.matrix.placements import for_matrix, refusal

        with bundle_session(Path(bundle)) as held:
            current = for_matrix(scene_ops._open(held, scene, runtime=True))
            if roles:
                raise refusal(current, "Project material checks take one asset at a time")
            return _matrix(current, engines, roles={})
    with open_bundle(bundle, runtime=True) as current:
        return _matrix(current, engines, roles)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# What one matrix request shares with each engine's report: the list of materials by role and the sheet's side of the
# picture comparison, drawn once. It travels here, set by _matrix for the length of the request, so that
# _engine_report(engine, bundle, out) keeps the three arguments every caller and stand-in gives it.
_REQUEST: contextvars.ContextVar = contextvars.ContextVar("greenware matrix request")


def _matrix(b, engines: list[str] | None, roles: dict[str, str] | None = None) -> MatrixResult:
    token = _REQUEST.set({"roles": roles, "sheet": {}})
    try:
        return _matrix_request(b, engines)
    finally:
        _REQUEST.reset(token)


def _matrix_request(b, engines: list[str] | None) -> MatrixResult:
    from greenware.errors import GreenwareError
    from greenware.matrix.engines import ENGINES, unknown_engine
    from greenware.ops.paths import shown

    folder = b.path
    sbox_step = "use greenware importers --sbox out/<asset> --out scratch/Assets for static ModelDoc sources"
    separate = {}
    # Only a list left out means the declared targets: an empty one is refused before this (ops/table.py).
    if engines is None:
        from greenware.ops import targets

        declared = targets.declared()
        if not declared.names:
            raise GreenwareError(
                "BAD_ARGUMENT", "no external readers selected for matrix",
                "choose an installed reader for this run with --engines three (engines=['three'] in Python), "
                "or save a workspace choice with greenware targets --use three. "
                "Use picture for a Greenware preview without an external reader.")
        chosen = list(declared.matrix_engines)
        if not chosen:
            if "roblox" in declared.names:
                raise GreenwareError("BAD_ARGUMENT", "Studio runs explicitly for these targets",
                                     "give engines=['roblox'] or --engines roblox for local mesh views")
            if "sbox" in declared.names:
                raise GreenwareError("BAD_ARGUMENT", "matrix cannot run the s&box editor", sbox_step)
            raise GreenwareError("BAD_ARGUMENT", "none of this workspace's targets is an engine matrix runs",
                                 f"name the engines, such as engines=['three', 'blender'], or declare more targets: "
                                 f"{targets.CHANGE}")
        if "roblox" in declared.names:
            separate["roblox"] = "Run matrix with --engines roblox on an uncompressed asset for local Studio mesh views."
        if "sbox" in declared.names:
            separate["sbox"] = "For a static asset, run greenware importers --sbox out/<asset> --out scratch/Assets."
    else:
        chosen = list(dict.fromkeys(engines))
    if not chosen:
        from greenware.ops.table import empty_list

        raise empty_list("matrix", matrix, "engines")
    for e in chosen:
        if e == "sbox":
            raise GreenwareError("UNKNOWN_ENGINE", "matrix cannot run the s&box editor", sbox_step)
        if e not in ENGINES and e != "roblox":
            raise unknown_engine(e)
    unsupported = {}
    if b.sidecar.get("compression") == "meshopt":
        unsupported = {e: GreenwareError("BAD_ARGUMENT", f"{e} needs an ordinary export.",
                                         "Export again without compress, or run matrix with engines=['three'].")
                       for e in chosen if e != "three"}
        if len(unsupported) == len(chosen):
            raise next(iter(unsupported.values()))
    elif "scene" in b.sidecar:
        from greenware.matrix.placements import SUPPORTED, refusal

        unsupported.update({e: refusal(b, f"{e} takes one asset at a time") for e in chosen if e not in SUPPORTED})
        if "unreal" in chosen and not b.sidecar["static_scene"]:
            unsupported["unreal"] = refusal(b, "Unreal instances static meshes only. Import moving or skinned assets separately")
        if "godot" in chosen:
            places = b.sidecar["scene"]["placements"]
            missing = sum(not p.get("key") for p in places)
            if missing:
                unsupported["godot"] = refusal(
                    b, f"Godot needs a unique key= on every scene.place(). Missing on {missing} of {len(places)}",
                    repair="In the scene program, keep existing keys and give each remaining placement a stable "
                           "name such as key='west_lamp', then rebuild and retry matrix with engines=['godot'].")
        if len(unsupported) == len(chosen):
            raise next(iter(unsupported.values()))
    reports = []
    picture_bytes: list[bytes | None] = []  # each report's picture as this request published it, for MCP
    for e in chosen:
        out = folder / "matrix" / e
        picture = None
        try:
            if e in unsupported:
                raise unsupported[e]
            report, picture = _engine_report(e, b, out)
        except GreenwareError as err:
            report = EngineReport(engine=e, ok=False, error=err.to_json()["error"])
        except OSError:
            err = GreenwareError("ENGINE_FAILED", f"{e} could not launch or access its matrix files",
                                 f"check the {e} executable and its matrix folder")
            report = EngineReport(engine=e, ok=False, error=err.to_json()["error"])
        reports.append(report)
        if report.picture:
            picture_bytes.append(picture)
    sheet = sheet_sha256 = ""
    sheet_bytes = None
    sheet_error = None
    if len(reports) > 1:
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from PIL.Image import DecompressionBombError

        from greenware.bundle.storage import _replace
        from greenware.matrix.contact import contact_sheet

        items = [(f"{r.engine}{' mesh rays' if r.engine == 'roblox' else ''} {'ok' if r.ok else 'FAILED'}",
                  folder / "matrix" / r.engine / "picture.png"
                  if r.picture else None) for r in reports]
        sheet_path = folder / "matrix" / "matrix.png"
        try:
            # Made aside and put in place with one replace: a reader finds the last whole sheet, never none.
            with TemporaryDirectory(dir=sheet_path.parent, prefix=".sheet-", ignore_cleanup_errors=True) as scratch:
                made = contact_sheet(items, Path(scratch) / "matrix.png")
                sheet_bytes = made.read_bytes()
                try:
                    _replace(made, sheet_path)
                except PermissionError:
                    sheet_error = f"Could not replace {shown(sheet_path)}. Close any viewer holding it open and check write access."
                    raise
            sheet, sheet_sha256 = shown(sheet_path), _sha256(sheet_bytes)
        except (OSError, ValueError, SyntaxError, DecompressionBombError):
            sheet_bytes = None
            sheet_error = sheet_error or "Could not create the contact sheet. Check the individual pictures and the matrix folder."
            try:  # an older request's sheet is not this request's
                sheet_path.unlink(missing_ok=True)
            except OSError:
                pass
    result = MatrixResult(
        bundle_generation=b.generation, asset=b.asset, bundle=shown(folder),
        ok=sheet_error is None and all(r.ok for r in reports), engines=reports, sheet=sheet,
        sheet_sha256=sheet_sha256, sheet_error=sheet_error, separate_targets=separate,
    )
    # MCP sends these bytes, taken before the bundle's lock was freed, never a later read of the paths.
    result._image_bytes = (sheet_bytes,) if sheet else tuple(picture_bytes)
    return result


def _bundle_files(bundle, nested=False) -> dict[str, tuple[str, int]]:
    """Each level's GLB in the bundle: its SHA-256 and byte length, read while the bundle is pinned."""
    files = {}
    levels = bundle.sidecar["levels"]
    if nested:
        levels = levels + bundle.sidecar.get("nested_levels", [])
    for level in levels:
        data = (bundle.path / level["file"]).read_bytes()
        files[level["file"]] = (_sha256(data), len(data))
    return files


def check_loaded(loaded, want: dict[str, tuple[str, int]], label: str = "loaded") -> tuple[list[str], list[dict]]:
    """The GLB files an importer says, from inside the engine, that it loaded (file, sha256, bytes), against the
    bundle's own files. A file not reported, or reported with other bytes, is a mismatch, named plainly."""
    expected = sorted(want)
    if not isinstance(loaded, list) or not loaded or not all(isinstance(f, dict) for f in loaded):
        return [f"{label}: the engine did not report the SHA-256 of the GLB files it loaded "
                f"(the bundle has {', '.join(expected)})"], []
    out: list[str] = []
    rows: list[dict] = []
    seen = set()
    for f in loaded:
        name, digest, size = f.get("file"), f.get("sha256"), f.get("bytes")
        if name not in want:
            out.append(f"{label}: the engine loaded {name!r}, which is not one of the bundle's level files "
                       f"({', '.join(expected)})")
            continue
        seen.add(name)
        own_digest, own_size = want[name]
        same = digest == own_digest and size == own_size
        rows.append({"file": name, "sha256": digest, "bytes": size, "same_as_bundle": same})
        if not isinstance(digest, str) or not digest:
            out.append(f"{label} {name}: the engine gave no SHA-256 for it")
        elif not same:
            out.append(f"{label} {name}: the engine read SHA-256 {str(digest)[:12]}... ({size} bytes), "
                       f"the bundle's file is {own_digest[:12]}... ({own_size} bytes)")
    out += [f"{label} {name}: not reported by the engine" for name in expected if name not in seen]
    return out, rows


def _pictures_lines(pictures: dict) -> list[str]:
    """What the picture check compared for one engine, in two lines: each measure's worst, where, and what is
    allowed; then how many part views were left out of a measure, and why (M2-08)."""
    views, allowed = pictures["views"], pictures["allowed"]
    at = max(views, key=lambda v: views[v]["outline"])
    said = [f"outline worst {pictures['worst_outline']:.1%} ({at}, allowed {allowed['outline']:.0%})"]
    for key, label, form, limit in (("worst_cover", "parts' cover worst", "{:.0%}", f"at least {allowed['cover']:.0%}"),
                                    ("worst_colour", "parts' colour worst", "{:g} of 255", f"{allowed['colour']}"),
                                    ("worst_hue", "hue worst", "{:.0f} degrees", f"{allowed['hue']}"),
                                    ("worst_see_through", "see-through level worst", "{:.0%} apart",
                                     f"{allowed['see_through']:.0%}"),
                                    ("darkest", "parts' brightness lowest", "{:.2f}",
                                     f"{allowed['brightness'][0]:g} to {allowed['brightness'][1]:g}"),
                                    ("brightest", "highest", "{:.2f}",
                                     f"{allowed['brightness'][0]:g} to {allowed['brightness'][1]:g}")):
        w = pictures.get(key)
        if w:
            said.append(f"{label} {form.format(w['value'])} ({w['part']}, {w['view']}; allowed {limit})")
    if pictures.get("light_gain"):
        lo, hi = pictures["light_gain"]
        said.append(f"light gain {lo:g} to {hi:g} (allowed {allowed['light_gain'][0]:g} to {allowed['light_gain'][1]:g})")
    lines = ["pictures against the sheet: " + "; ".join(said)]
    left = pictures.get("left_out") or {}
    if left:
        lines.append("pictures: left out of a measure, by part and view: "
                     + "; ".join(f"{n} ({why})" for why, n in sorted(left.items())))
    return lines


def _engine_report(engine, bundle, out) -> tuple[EngineReport, bytes | None]:
    from greenware.matrix.run import report_workspace

    request = _REQUEST.get({"roles": None, "sheet": {}})  # outside a request: no roles, the sheet drawn for this one
    panels = {} if engine == "three" else None
    with report_workspace(out, panels=panels) as work:
        if engine == "roblox":
            from greenware.ops.roblox_native import matrix_report

            return matrix_report(bundle, work, out, request["roles"], request["sheet"])
        report, picture = _checked_report(engine, bundle, work, out, request["roles"], request["sheet"])
        if engine == "three" and not report.ok and "scene" not in bundle.sidecar:
            _sampling_recheck(report, bundle, work, request["roles"], request["sheet"].get("drawn"))
        if panels is not None:
            panels["checks"] = report.checks
        return report, picture


def _sampling_recheck(report, bundle, work, roles, reference=None):
    """Keep the original reading and separately qualify sparse samples on the same locked asset."""
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from greenware.errors import GreenwareError
    from greenware.matrix.sheet import DETAIL_VIEW, SCENE_SIZE, SIZE, view_faults

    views = report.checks.get("pictures", {}).get("views", {})
    faults = [fault for name, view in views.items() for fault in view_faults(name, "three", view)]
    if not faults or report.mismatches != faults:
        return  # Missing pictures, load errors and structural differences need other checks.
    from greenware.matrix.sampling import explain, qualification

    panels = explain(report, bundle, work, work / "sampling", reference, views)
    prefix = f"Sampling check at {SCENE_SIZE} px on the same GLB"
    token = DETAIL_VIEW.set(True)
    try:
        with TemporaryDirectory(dir=work, prefix="sampling-") as folder:
            probe = Path(folder)
            cache = {}
            second, _ = _checked_report("three", bundle, probe, probe, roles, cache)
            report.timing_s += second.timing_s
            detail = {"size": SCENE_SIZE, "ok": second.ok, "mismatches": second.mismatches,
                      "loaded": second.loaded, "pictures": second.checks.get("pictures", {})}
            larger = explain(second, bundle, probe, work / "sampling", cache.get("drawn"), views, detail=True)
            if larger:
                detail["detail_panels"] = larger
            resolved = qualification(report, second, larger, len(bundle.sidecar.get("parts", [])))
            if resolved:
                detail.update(qualified=resolved, original_ok=False, original_mismatches=report.mismatches)
                detail["message"] = (f"Warning: {SIZE} px comparison failed on a sparse sample. "
                                     f"{prefix} passed with enough shared pixels. Original readings follow.")
            elif second.ok:
                detail["message"] = (f"{prefix} passed. The {SIZE} px comparison still failed. "
                                     "Inspect fine edges and adjacent colours before editing the asset.")
            else:
                detail["message"] = f"{prefix} also failed. See checks.sampling_recheck for differences."
    except (GreenwareError, OSError, ValueError) as error:
        detail = {"size": SCENE_SIZE, "ok": None,
                  "message": f"{prefix} unavailable ({type(error).__name__}). The original failure stands."}
    finally:
        DETAIL_VIEW.reset(token)
    if detail.get("qualified"):
        report.ok = True
        report.mismatches = []
    if panels:
        detail["original_panels"] = panels
    report.checks["sampling_recheck"] = detail


def _reference(bundle, sheet: dict | None):
    """The sheet's side views, drawn once for every engine of this request (matrix/sheet.py), or why they could not
    be drawn: a refusal of the renderer (GreenwareError), a file it could not read (OSError) or a value it could not
    take (ValueError). Each engine whose pictures needed them then fails, saying so; anything else is not caught."""
    from greenware.errors import GreenwareError
    from greenware.matrix.sheet import draw_reference

    if sheet is None:
        sheet = {}
    if "drawn" not in sheet:
        try:
            sheet["drawn"] = draw_reference(bundle)
        except (GreenwareError, OSError, ValueError) as error:
            sheet["drawn"] = f"{type(error).__name__}: {error}"
    return sheet["drawn"]


def _checked_report(engine, bundle, work, out, roles=None, sheet=None) -> tuple[EngineReport, bytes | None]:
    from greenware.errors import GreenwareError
    from greenware.matrix.compare import compare
    from greenware.matrix.engines import FRAMES
    from greenware.matrix.run import run_engine
    from greenware.ops.paths import shown

    from greenware.matrix.sheet import VIEWS_FILE, write_views

    # The sheet's camera and sun in this engine's frame, for its pictures to compare with the sheet (M2-08). A failure
    # here is Greenware's own and fails this engine, saying what failed: a value the views could not be worked out
    # from (ValueError, LookupError, ArithmeticError, a GreenwareError from the bundle) or a file that could not be
    # written (OSError). Anything else is not caught. The engine still runs, so its other checks are still made.
    views_failed = None
    try:
        write_views(engine, bundle, work)
    except (GreenwareError, OSError, ValueError, LookupError, ArithmeticError) as error:
        views_failed = (f"pictures: Greenware could not work out or write the sheet's views for {engine} "
                        f"(matrix/sheet.py write_views, {VIEWS_FILE}): {type(error).__name__}: {error}")
    receipt, seconds = run_engine(engine, bundle.path, work)
    try:
        if not isinstance(receipt.get("asset"), str) or not receipt["asset"]:
            raise ValueError("missing asset name")
        if "scene" in bundle.sidecar:
            from greenware.matrix.placements import compare_placements

            mismatches, checks = compare_placements(engine, receipt, bundle)
        else:
            mismatches, checks = compare(engine, receipt, bundle, roles)
        own = _bundle_files(bundle, nested=engine == "unreal" and "scene" in bundle.sidecar)
        wrong, loaded = check_loaded(receipt.get("loaded"), own)
        mismatches += wrong
        if engine == "three" and isinstance(receipt.get("plain"), dict):  # the plain viewer's own load of level 0
            first = bundle.sidecar["levels"][0]["file"]
            mismatches += check_loaded(receipt["plain"].get("loaded"), {first: own[first]}, "plain viewer loaded")[0]
    except (LookupError, TypeError, ValueError, AttributeError, ArithmeticError, RecursionError) as error:
        with (work / "log.txt").open("a", encoding="utf-8") as log:
            log.write(f"\nInvalid native receipt: {type(error).__name__}: {error}\n")
        raise GreenwareError("ENGINE_FAILED", f"{engine} returned an invalid receipt",
                             f"read {engine}/log.txt in the matrix folder") from error
    # The pictures, outside the receipt's own checks above: an error in Greenware's drawing or measuring is never
    # blamed on the engine's receipt. compare_pictures checks the receipt's own sheet_views itself.
    from greenware.matrix.sheet import compare_pictures

    if views_failed:
        mismatches.append(views_failed)
        checks["pictures"] = {"failed": views_failed}
    else:
        # An importer of M2-08 or later says so by carrying sheet_views in its receipt, even when it drew none.
        reference = _reference(bundle, sheet) if "sheet_views" in receipt else None
        picture_mismatches, checks["pictures"] = compare_pictures(
            engine, receipt, work, reference, bundle, project_slots=frozenset(checks.get("bound", ())))
        mismatches += picture_mismatches
    try:
        report = EngineReport(
            engine=engine, ok=not mismatches, engine_version=receipt.get("engine_version", ""),
            importer=receipt.get("importer", ""), frame=FRAMES[engine].name,
            receipt=shown(out / "receipt.json"),
            picture=shown(out / receipt["picture"]) if receipt.get("picture") else "",
            renderer=receipt.get("renderer", ""), skipped=receipt.get("skipped", []),
            mismatches=mismatches, checks=checks, loaded=loaded, timing_s=round(seconds, 2),
        )
    except (LookupError, TypeError, ValueError, AttributeError, ArithmeticError, RecursionError) as error:
        with (work / "log.txt").open("a", encoding="utf-8") as log:
            log.write(f"\nInvalid native receipt: {type(error).__name__}: {error}\n")
        raise GreenwareError("ENGINE_FAILED", f"{engine} returned an invalid receipt",
                             f"read {engine}/log.txt in the matrix folder") from error
    receipt["bundle_generation"] = bundle.generation
    data = (json.dumps(receipt, indent=2) + "\n").encode("utf-8")
    (work / "receipt.json").write_bytes(data)
    digests = {"receipt": _sha256(data)}
    picture = None
    if receipt.get("picture") and (work / receipt["picture"]).is_file():
        picture = (work / receipt["picture"]).read_bytes()
        digests["picture"] = _sha256(picture)
    if engine == "three" and (work / "plain.png").is_file():
        digests["plain"] = _sha256((work / "plain.png").read_bytes())
    report.files_sha256 = digests
    return report, picture
