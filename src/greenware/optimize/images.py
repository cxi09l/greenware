"""Map-aware image coding for standalone browser copies.

Colour codecs often share chroma among four pixels. That can move highlights
or bend normals when every colour channel actually stores independent data.
Here a linear map always uses a lossless codec after any bounded rounding.
"""
from __future__ import annotations

from io import BytesIO

import numpy as np
from PIL import Image, features

from greenware.bundle.storage import bad_bundle


def mip_bytes(w, h):
    """RGBA8 allocation estimate, including all floor-sized mips."""
    size = 0
    while True:
        size += w*h*4
        if w == h == 1:
            return size
        w, h = max(w//2, 1), max(h//2, 1)


def _webp(pixels, *, lossless, quality):
    sink = BytesIO()
    Image.fromarray(pixels).save(sink, "WEBP", lossless=lossless, quality=quality, method=4, exact=True)
    return sink.getvalue()


def _measure(a, b, normal_scales):
    """Measure the worst component exactly. Angles are between decoded unit vectors."""
    if b.shape != a.shape or a.shape[2] == 4 and not np.array_equal(a[..., 3], b[..., 3]):
        return None
    delta = np.abs(a[..., :3].astype("i2")-b[..., :3]).astype("u1")
    hist = np.bincount(delta.ravel(), minlength=256)
    mse = float(hist @ np.arange(256, dtype="f8")**2 / delta.size)
    measures = dict(max_delta=int(delta.max()), p99_delta=int(np.searchsorted(
        hist.cumsum(), .99*delta.size)), rms=round(mse**.5, 4))
    if normal_scales:
        maximum = percentile = 0.
        for scale in normal_scales:
            counts = np.zeros(18001, dtype="i8")
            # Unit direction is invariant to common scaling. Avoid overflow when
            # a material strongly amplifies the X and Y components.
            multiplier = np.array([scale, scale, 1.], dtype="f8") / max(1., abs(scale))
            for y in range(0, len(a), 128):
                p, q = ((z[y:y+128, :, :3].astype("f8")-127.5)*multiplier for z in (a, b))
                cross = np.linalg.norm(np.cross(p, q), axis=-1)
                dot = np.einsum("ijk,ijk->ij", p, q)
                angle = np.ceil(100*np.degrees(np.arctan2(cross, dot))).astype("i4")
                counts += np.bincount(np.minimum(18000, angle.ravel()), minlength=len(counts))
            maximum = max(maximum, int(np.flatnonzero(counts)[-1])/100)
            percentile = max(percentile, int(np.searchsorted(counts.cumsum(), counts.sum()*.99))/100)
        measures.update(max_degrees=maximum, p99_degrees=percentile, normal_scales=list(normal_scales))
    return measures


def _rounded(pixels, step):
    """Anchor white, black and the neutral normal exactly."""
    table = np.arange(256, dtype=int)-128
    table = (128+step*np.rint(table/step)).clip(0, 255).astype("u1")
    table[[0, 255]] = [0, 255]
    candidate = pixels.copy()
    candidate[..., :3] = table[pixels[..., :3]]
    return candidate


def transcode(raw, roles, profile, *, normal_scales=()):
    """Choose a smaller encoding only if its decoded pixels pass this map's bounds."""
    try:
        with Image.open(BytesIO(raw), formats=["PNG"]) as image:
            if image.mode not in ("RGB", "RGBA") or image.n_frames != 1:
                raise bad_bundle("web maps require single-frame RGB or RGBA PNGs")
            w, h = image.size
            # Pillow exposes some 16-bit PNGs as 8-bit RGB. Check IHDR before
            # conversion. Preserve uncommon transfer functions and colour keys.
            keep = (raw[24] != 8 or "transparency" in image.info or "icc_profile" in image.info
                    or "gamma" in image.info or w*h > 4096**2 or max(w, h) > 16383)
            if keep:
                image.verify()
            else:
                source = np.asarray(image)
    except (OSError, ValueError, Image.DecompressionBombError):
        raise bad_bundle("could not read the embedded PNG") from None

    linear = roles and roles <= {"normal", "orm"}
    colour = roles and roles <= {"base", "emissive"}
    normal = "normal" in roles
    scales = tuple(sorted({1., *normal_scales})) if normal else ()
    if not all(np.isfinite(scale) for scale in scales):
        raise bad_bundle("a material has a nonfinite normal strength")
    measures = dict(max_delta=0, p99_delta=0, rms=0.)
    if normal:
        measures.update(max_degrees=0., p99_degrees=0., normal_scales=list(scales))
    encoded, codec = raw, "png"

    def consider(payload, label):
        nonlocal encoded, measures, codec
        if len(payload) >= len(encoded):
            return False
        with Image.open(BytesIO(payload), formats=["WEBP"]) as image:
            if source.shape[-1] == 4 and image.mode == "RGB":
                image = image.convert("RGBA")
            decoded = np.asarray(image)
        result = _measure(source, decoded, scales)
        if result is None:
            return False
        if label == "webp" and (result["p99_delta"] > 18 or result["rms"] > 6.):
            return False
        if label == "webp-rounded" and (result["max_delta"] > 3 or
                normal and (result["p99_degrees"] > 1.65 or result["max_degrees"] > 2.5)):
            return False
        if label == "webp-exact" and result["max_delta"]:
            return False
        encoded, measures, codec = payload, result, label
        return True

    if not keep and features.check("webp"):
        if profile == "balanced" and colour:
            consider(_webp(source, lossless=False, quality=92), "webp")
        elif profile == "balanced" and linear:
            for step in (6, 4, 2):
                candidate = _rounded(source, step)
                if consider(_webp(candidate, lossless=True, quality=70), "webp-rounded"):
                    break
        if codec == "png" or len(encoded) > .7*len(raw):
            consider(_webp(source, lossless=True, quality=70), "webp-exact")
    return encoded, dict(codec=codec, width=w, height=h, roles=sorted(roles),
                         input_bytes=len(raw), output_bytes=len(encoded),
                         mip_bytes=mip_bytes(w, h), **measures)
