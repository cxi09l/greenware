"""Native-scale diagnostic panels for the original and larger three.js comparisons."""
from __future__ import annotations

import hashlib
from io import BytesIO

import numpy as np
from PIL import Image

from greenware.matrix.sheet import FILE, VIEWS, _inner, _picture_groups, view_faults


def panel(path, sheet, engine, ids, groups, overrides, view, group):
    """Preserve the raw pixels, occupancy delta and exact colour sample in a 2 by 2 crop."""
    a = sheet[..., 3] > 127
    b = engine[..., 3] > 127
    sample = np.zeros_like(a)
    if group is not None:
        row = view.get("parts", {}).get(group, {})
        if row.get("sample_pixels"):
            sample = a & b & _inner(np.isin(ids, [i for i, g in groups.items() if g == group]))
            if row.get("project_pixels") and row.get("colour_pixels") == row["sample_pixels"]:
                sample &= ~np.isin(ids, list(overrides))
            if int(sample.sum()) != row["sample_pixels"]:
                raise ValueError("colour sample changed")
    y, x = np.nonzero((a ^ b) | sample)
    if not len(x):
        y, x = np.nonzero(a | b)
    if len(x):
        x0, y0 = max(0, int(x.min())-3), max(0, int(y.min())-3)
        x1, y1 = min(a.shape[1], int(x.max())+4), min(a.shape[0], int(y.max())+4)
    else:
        x0, y0, x1, y1 = 0, 0, a.shape[1], a.shape[0]
    box = np.s_[y0:y1, x0:x1]
    w, h = x1-x0, y1-y0
    pixels = np.zeros((h*2, w*2, 4), dtype=np.uint8)
    pixels[:h, :w], pixels[:h, w:] = sheet[box], engine[box]
    pixels[h:, :, 3] = 255
    delta = pixels[h:, :w, :3]
    delta[(a & b)[box]] = 100
    delta[(a & ~b)[box]] = (255, 0, 170)
    delta[(~a & b)[box]] = (0, 220, 255)
    pixels[h:, w:, :3][sample[box]] = 255
    buf = BytesIO()
    Image.fromarray(pixels).save(buf, format="PNG")
    data = buf.getvalue()
    path.write_bytes(data)
    return dict(file=path.name, sha256=hashlib.sha256(data).hexdigest(), crop_xywh=[x0, y0, w, h],
                sheet=int(a.sum()), engine=int(b.sum()), difference=int((a ^ b).sum()),
                common=int((a & b).sum()), group=group, sample_pixels=int(sample.sum()))


def explain(report, bundle, folder, destination, reference, original, *, detail=False):
    """One native crop per failed view. Choose the same named part at both resolutions."""
    if not isinstance(reference, dict):
        return {}
    try:
        groups, _, _ = _picture_groups(bundle)
    except (ValueError, OSError):
        return {}
    slots = report.checks.get("bound", {})
    overrides = {int(p["id"]) for p in bundle.sidecar.get("parts", [])
                 if (p.get("slot") or p.get("material")) in slots}
    views = report.checks.get("pictures", {}).get("views", {})
    panels = {}
    for name in VIEWS:
        if name not in original or name not in views or not view_faults(name, "three", original[name]):
            continue
        parts = original[name]["parts"]
        candidates = (k for k, p in parts.items() if p.get("compared") and p.get("sample_pixels"))
        group = max(candidates, key=lambda k: (parts[k].get("hue_off") or 0, parts[k].get("off") or 0),
                    default=None)
        sheet, ids = reference[name]
        path = destination / f"sampling-{name}{'-detail' if detail else ''}.png"
        try:
            destination.mkdir(exist_ok=True)
            with Image.open(folder / FILE.format(name)) as im:
                if im.size != (sheet.shape[1], sheet.shape[0]):
                    raise ValueError("unexpected resolution")
                pixels = np.array(im.convert("RGBA"))
            panels[name] = panel(path, sheet, pixels, ids, groups, overrides, views[name], group)
        except (OSError, ValueError) as error:
            panels[name] = {"unavailable": type(error).__name__}
    return panels


def publish_panels(work, out, checks):
    """Only three.js owns these optional files. A locked PNG cannot invalidate a measured result."""
    import os

    detail = checks.get("sampling_recheck", {})
    saved, stale = [], []
    for key, suffix in (("original_panels", ""), ("detail_panels", "-detail")):
        entries = detail.get(key, {})
        for name in VIEWS:
            path = out / f"sampling-{name}{suffix}.png"
            row = entries.get(name, {})
            if row.get("file") == path.name:
                try:
                    os.replace(work / "sampling" / path.name, path)
                    saved.append(path.name)
                    continue
                except OSError as exc:
                    entries[name] = {"unavailable": type(exc).__name__}
            try:
                path.unlink(missing_ok=True)
            except OSError:
                stale.append(path.name)
    if saved:
        detail["message"] += " Comparison panels in matrix/three: " + ", ".join(saved)
    if stale:
        checks["unretired_sampling_files"] = stale

def qualification(first, second, panels, part_count):
    """Name the sparse measurements that a complete same-file repeat actually resolved."""
    from greenware.matrix.sheet import HUE_CHROMA, MIN_PIXELS, PICTURE_ALLOWED, SCENE_SIZE, SIZE

    if (first.engine != "three" or second.engine != "three" or first.ok or not second.ok
            or first.error or second.error or second.mismatches or not first.loaded or first.loaded != second.loaded
            or not all(row.get("same_as_bundle") and row.get("sha256") for row in second.loaded)):
        return []
    small = first.checks.get("pictures", {}).get("views", {})
    large = second.checks.get("pictures", {}).get("views", {})
    if set(small) != set(VIEWS) or set(large) != set(VIEWS):
        return []
    scale = SCENE_SIZE // SIZE
    minimum = scale * MIN_PIXELS
    reasons, faults = [], []
    for name, view in small.items():
        better = large[name]
        if view_faults(name, "three", better):
            return []
        if not (errors := view_faults(name, "three", view)):
            continue
        faults.extend(errors)
        if panels.get(name, {}).get("common", 0) < minimum:
            return []
        # Exclude gain, coverage, transparency, brightness and channel errors.
        # Only remove a measurement from this local copy after proving it again.
        remaining = dict(view, parts=dict(view["parts"]))
        if view["outline"] > PICTURE_ALLOWED["outline"]:
            sample = view.get("sampling", {})
            if part_count != 1 or any(
                sample.get(side, {}).get("mean_cross_section_px", 3) > 2
                or sample.get(side, {}).get("pixels", minimum) >= minimum for side in ("sheet", "engine")
            ):
                return []
            remaining["outline"] = 0
            reasons.append(dict(view=name, measure="outline", shared_pixels=panels[name]["common"]))
        for group, part in view["parts"].items():
            if (part.get("hue_off") or 0) <= PICTURE_ALLOWED["hue"]:
                continue
            measured = better["parts"].get(group, {})
            count = part.get("sample_pixels", 0)
            rgb = measured.get("engine") or []
            if (len(rgb) != 3 or max(rgb) - min(rgb) < HUE_CHROMA
                    or not MIN_PIXELS <= count < minimum or not measured.get("compared")
                    or measured.get("hue_off") is None or measured.get("sample_pixels", 0) < scale * count):
                return []
            remaining["parts"][group] = dict(part, hue_off=None)
            reasons.append(dict(view=name, measure="hue", part=group, shared_pixels=measured["sample_pixels"]))
        if view_faults(name, "three", remaining):
            return []
    return reasons if faults == first.mismatches else []
