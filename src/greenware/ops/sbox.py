"""Local static s&box sources. Only the editor can say what it compiled from them."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import stat
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from greenware.bundle.read import Bundle, node_rest, open_bundle
from greenware.bundle.storage import bad_bundle, bundle_session, publish, relative_file
from greenware.errors import GreenwareError
from greenware.ops.paths import shown

MANIFEST = "greenware.sbox.json"
FORMAT = "greenware-sbox-1"
HEADER = ("<!-- kv3 encoding:text:version{e21c7f3c-8a33-41c5-9977-a76d3a32aa0d} "
          "format:modeldoc29:version{3cec427c-1b0e-4d48-a90a-0436f33a6041} -->\n")
AXES = [2, 0, 1]  # glTF metres to Source inches, +X forward, +Y left, +Z up
INCH = .0254


def _unsupported(message):
    return GreenwareError("SBOX_UNSUPPORTED", message, "export a static asset with distinct portable names")


def _name(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", name):
        raise bad_bundle("an s&box name must use letters, digits, dashes and underscores")
    return name.lower()


def _attachments(bundle):
    """Conjugate each GLB frame into Source space, then extract pitch, yaw and roll in degrees."""
    frames = node_rest(bundle.levels[0][0])
    result = []
    names = set()
    for row in bundle.sidecar.get("attachments", []):
        name = row["name"]
        if _name(name) in names or row["node"] != "socket_" + name:
            raise bad_bundle("ambiguous attachment point")
        names.add(_name(name))
        m = frames[row["node"]]
        r = m[AXES][:, AXES]
        if not np.isfinite(m).all() or not np.allclose(r.T @ r, np.eye(3), atol=1e-6):
            raise bad_bundle("invalid attachment frame")
        horizontal = math.hypot(r[0, 0], r[1, 0])
        pitch = math.atan2(-r[2, 0], horizontal)
        if horizontal > 1e-8:
            yaw, roll = math.atan2(r[1, 0], r[0, 0]), math.atan2(r[2, 1], r[2, 2])
        else:
            yaw, roll = math.atan2(-r[0, 1], r[1, 1]), 0.
        result.append({"name": name, "origin": (m[AXES, 3] / INCH).tolist(),
                       "angles": [math.degrees(a) for a in (pitch, yaw, roll)]})
    return result


def _kv(value, indent=""):
    """The small KV3 subset used by ModelDoc. Only fixed keys, never pasted source text."""
    if isinstance(value, dict):
        entries = [key + " = " + _kv(item, indent + "\t") for key, item in value.items()]
        left, right = "{", "}"
    elif isinstance(value, list) and value and isinstance(value[0], dict):
        entries = [_kv(item, indent + "\t") + "," for item in value]
        left, right = "[", "]"
    else:
        return json.dumps(value, allow_nan=False)
    return left + "".join("\n" + indent + "\t" + item for item in entries) + "\n" + indent + right


def _model(name, mesh, materials, points):
    remaps = [{"from": Path(path).name, "to": path} for path in materials.values()]
    default = {"_class": "DefaultMaterialGroup", "remaps": remaps, "use_global_default": False}
    render = {"_class": "RenderMeshFile", "name": name, "filename": mesh,
              "import_translation": [0., 0., 0.], "import_rotation": [0., 0., 0.], "import_scale": 1.,
              "align_origin_x_type": "None", "align_origin_y_type": "None", "align_origin_z_type": "None",
              "parent_bone": "", "import_filter": {"exclude_by_default": False, "exception_list": []}}
    children = [{"_class": "MaterialGroupList", "children": [default]},
                {"_class": "RenderMeshList", "children": [render]}]
    if points:
        attachments = [{"_class": "Attachment", "name": p["name"], "parent_bone": "",
                        "relative_origin": p["origin"], "relative_angles": p["angles"],
                        "weight": 1., "ignore_rotation": False} for p in points]
        children.append({"_class": "AttachmentList", "children": attachments})
    root = {"_class": "RootNode", "children": children, "model_archetype": "",
            "primary_associated_entity": "", "anim_graph_name": ""}
    return (HEADER + _kv({"rootNode": root}) + "\n").encode("ascii")


def _image(data):
    if data is None:
        return Image.new("RGBA", (4, 4), "white")
    try:
        with Image.open(BytesIO(data), formats=["PNG"]) as source:
            return source.convert("RGBA")
    except (OSError, Image.DecompressionBombError):
        raise bad_bundle("an s&box texture is not a readable embedded PNG") from None


def _factor(value):
    if type(value) not in (float, int) or not 0 <= value <= 1:
        raise bad_bundle("a material factor falls outside zero through one")
    return value


def _material(prefix, name, mat, prim, skipped):
    """Standard shader inputs. glTF colours are sRGB bytes multiplied by linear factors."""
    files = {}
    lines = ["Layer0", "{", '\tshader "standard.vfx"']

    def texture(key, suffix, image):
        path = f"{name}_{suffix}.png"
        data = BytesIO()
        image.save(data, "PNG")
        files[path] = data.getvalue()
        lines.append(f'\tTexture{key} "{prefix}/{path}"')

    # The standard shader's inputs are individual texture files. Bake the
    # glTF factors into these linear data channels before handing them off.
    if prim.normal_image is None:
        lines.append('\tTextureNormal "materials/default/default_normal.tga"')
    else:
        scale = mat["normalTexture"].get("scale", 1.)
        if type(scale) not in (float, int) or not math.isfinite(scale) or scale < 0:
            raise bad_bundle("a normal scale must be finite and nonnegative")
        raw = _image(prim.normal_image).convert("RGB")
        if scale != 1.:
            xyz = np.asarray(raw, dtype=np.float64) / 127.5 - 1.
            xyz[..., :2] *= scale
            xyz /= np.linalg.norm(xyz, axis=2, keepdims=True)
            raw = Image.fromarray(np.rint((xyz + 1.) * 127.5).clip(0, 255).astype(np.uint8))
        texture("Normal", "normal", raw)
    if prim.occlusion_image is None:
        lines.append('\tTextureAmbientOcclusion "materials/default/default_ao.tga"')
    else:
        strength = _factor(mat["occlusionTexture"].get("strength", 1.))
        red = _image(prim.occlusion_image).getchannel("R")
        texture("AmbientOcclusion", "ao", red.point(lambda v: 255. - strength * (255. - v)))
    pbr = mat["pbrMetallicRoughness"]
    red, green, blue, alpha = map(_factor, pbr["baseColorFactor"])
    base = _image(prim.base_image)
    channels = []
    for channel, factor in zip(base.split(), (red, green, blue)):
        values = np.arange(256) / 255.
        linear = np.where(values <= .04045, values / 12.92, ((values + .055) / 1.055) ** 2.4) * factor
        srgb = np.where(linear <= .0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - .055)
        channels.append(channel.point(np.rint(255 * srgb).astype(int).tolist()))
    texture("Color", "color", Image.merge("RGB", channels))
    mr = _image(prim.mr_image)
    rough, metal = _factor(pbr["roughnessFactor"]), _factor(pbr["metallicFactor"])
    texture("Roughness", "rough", mr.getchannel("G").point(lambda v: v * rough))
    if prim.mr_image is not None:
        lines.append("\tF_METALNESS_TEXTURE 1")
        texture("Metalness", "metal", mr.getchannel("B").point(lambda v: v * metal))
    else:
        lines.append(f'\tg_flMetalness "{metal:.8f}"')
    if mat.get("doubleSided"):
        lines.append("\tF_RENDER_BACKFACES 1")
    mode = mat.get("alphaMode", "OPAQUE")
    if mode in ("MASK", "BLEND"):
        texture("Translucency", "trans", base.getchannel("A").point(lambda v: v * alpha))
        if mode == "MASK":
            cutoff = _factor(mat.get("alphaCutoff", .5))
            lines.extend(["\tF_ALPHA_TEST 1", f'\tg_flAlphaTestReference "{cutoff:.8f}"'])
        else:
            lines.append("\tF_TRANSLUCENT 1")
    elif mode != "OPAQUE":
        raise bad_bundle("unknown material alpha mode")
    if "emissiveFactor" in mat:
        skipped.add("material glow")
    files[name + ".vmat"] = ("\n".join(lines) + "\n}\n").encode("ascii")
    return files


def _level(bundle, index, prefix, points, files, materials, skipped):
    doc, prims = bundle.levels[index]
    if doc.get("skins") or doc.get("animations") or any(p.joints is not None for p in prims):
        raise _unsupported("s&box ModelDoc export cannot keep skinning or animation")
    if any(p.get("mode", 4) != 4 or p.get("targets") for mesh in doc["meshes"] for p in mesh["primitives"]):
        raise _unsupported("s&box needs triangle meshes without morph targets")
    if any("scale" in n or "matrix" in n for n in doc["nodes"]):
        raise _unsupported("s&box needs Greenware's rigid node frames")
    name = bundle.asset.lower() + (f"_far{index}" if index else "")
    mesh, model = f"{prefix}/{name}.obj", f"{prefix}/{name}.vmdl"
    by_name = {m["name"]: m for m in doc["materials"]}
    if len(by_name) != len(doc["materials"]):
        raise bad_bundle("duplicate material name in the GLB")
    bindings = {}
    obj = BytesIO()
    obj.write(f"mtllib {name}.mtl\no {name}\n".encode("ascii"))
    first = 1
    triangles, area = 0, 0.
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    for prim, xyz, normals in bundle.at_rest(index):
        slot = prim.material
        key = "gw_" + _name(slot)
        if slot not in bindings:
            path = f"{prefix}/{key}.vmat"
            if slot not in materials and path in materials.values():
                raise _unsupported("two material slots differ only in case")
            bindings[slot] = materials[slot] = path
            for filename, data in _material(prefix, key, by_name[slot], prim, skipped).items():
                if files.setdefault(filename, data) != data:
                    raise _unsupported(f"slot {slot} changes its material between levels")
        if prim.uv_sets:
            skipped.add("extra UV sets")
        if prim.colors is not None:
            skipped.add("vertex colours")
        indices = prim.indices
        if (not len(xyz) or not len(indices) or normals.shape != xyz.shape or prim.uv0.shape != (len(xyz), 2)
                or indices.dtype.kind not in "iu" or indices.min() < 0 or indices.max() >= len(xyz)
                or not all(np.isfinite(a).all() for a in (xyz, normals, prim.uv0))):
            raise bad_bundle("invalid mesh positions, normals, UVs or triangle indices")
        # ModelDoc rotates OBJ (x, y, z) into Source (z, x, y) on import.
        # Use inches in glTF axes in the OBJ. The manifest describes the compiled model.
        inches = xyz / INCH
        a, b, c = inches[indices].transpose(1, 0, 2)
        area += float(np.linalg.norm(np.cross(b - a, c - a), axis=1).sum()) / 2
        triangles += len(indices)
        lo, hi = np.minimum(lo, inches.min(axis=0)[AXES]), np.maximum(hi, inches.max(axis=0)[AXES])
        # Wavefront indices start at one and continue across materials.
        # Each GLB vertex already carries its seam-specific normal and UV.
        corners = np.column_stack((inches, normals, prim.uv0[:, 0], 1. - prim.uv0[:, 1].astype(float)))
        for row in corners:
            obj.write(("v %.9f %.9f %.9f\nvn %.9f %.9f %.9f\nvt %.9f %.9f\n" % tuple(row)).encode("ascii"))
        obj.write(f"usemtl {key}\n".encode("ascii"))
        for a, b, c in indices.astype(np.int64) + first:
            obj.write(f"f {a}/{a}/{a} {b}/{b}/{b} {c}/{c}/{c}\n".encode("ascii"))
        first += len(corners)
    if not triangles or triangles != bundle.sidecar["levels"][index]["triangles"]:
        raise bad_bundle("the mesh triangle count disagrees with its sidecar")
    files[name + ".obj"] = obj.getvalue()
    files[name + ".mtl"] = "".join(f"newmtl {Path(path).stem}\nKd 1 1 1\n\n"
                                   for path in bindings.values()).encode("ascii")
    files[name + ".vmdl"] = _model(name, mesh, bindings, points)
    return {"model": model, "mesh": mesh, "triangles": triangles, "area_inches2": area,
            "min_inches": lo.tolist(), "max_inches": hi.tolist(), "materials": bindings}


def _sources(bundle: Bundle):
    gameplay = bundle.sidecar.get("gameplay", {})
    if gameplay.get("damage"):
        raise GreenwareError("SBOX_UNSUPPORTED", "A static ModelDoc file would show all damage states at once.",
                             "build a separate static asset with only the desired state and export that bundle")
    files, materials = {}, {}
    prefix = "models/greenware/" + _name(bundle.asset)
    points = _attachments(bundle)
    skipped = {"project material bindings"}
    if gameplay.get("collision"):
        skipped.add("collision")
    for key in ("behaviours", "joints", "gameplay", "values", "slots"):
        if bundle.sidecar.get(key):
            skipped.add(key)
    if len(bundle.levels) > 1:
        skipped.add("automatic far-level switching")
    levels = [_level(bundle, i, prefix, points, files, materials, skipped) for i in range(len(bundle.levels))]
    return files, {"format": FORMAT, "asset": bundle.asset, "bundle_generation": bundle.generation,
                   "model": levels[0]["model"], "levels": levels, "materials": materials,
                   "attachments": points, "skipped": sorted(skipped)}


def _conflict(reason):
    return GreenwareError("IMPORTER_CONFLICT", reason,
                          "keep your edits and choose a fresh Assets folder outside the bundle")


def _check_path(path, *, file=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (file and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1))
            or (not file and not stat.S_ISDIR(info.st_mode))):
        raise _conflict(f"{path.name} is linked or has the wrong file type")


def _check_spelling(path):
    if path.parent.is_dir():
        for p in path.parent.iterdir():
            if p.name.casefold() == path.name.casefold() and p.name != path.name:
                raise _conflict(f"{path.name} differs only in case from {p.name}")


def _target(bundle, out):
    root = Path(out).expanduser()
    target = Path(os.path.abspath(root))
    if target != root.resolve() or target.is_relative_to(bundle.path) or bundle.path.is_relative_to(target):
        raise _conflict("the Assets root follows a link or overlaps the source bundle")
    for parent in reversed(target.parents):
        _check_path(parent)
    # Use the same portable-name rules as a bundle, including Windows device names.
    name = _name(bundle.asset)
    relative_file(target, name)
    for entry in (target, target / "models", target / "models/greenware", target / "models/greenware" / name):
        _check_spelling(entry)
        _check_path(entry)
    return entry


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _json(doc):
    return (json.dumps(doc, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _family(name):
    # A VMAT and all its input images belong to the same artist.
    match = re.fullmatch(r"(gw_[a-z][a-z0-9_-]{0,63})(?:\.vmat|_(?:color|rough|metal|trans)\.png)", name)
    return match[1] if match else None


def _previous(folder, asset):
    path = folder / MANIFEST
    _check_spelling(path)
    _check_path(path, file=True)
    if not path.exists():
        return {}, set()
    raw = path.read_bytes()
    try:
        record = json.loads(raw)
        checksum = record.pop("manifest_sha256")
        previous = record["files"]
        kept = set(record["preserved"])
        if (record["format"] != FORMAT or record["asset"] != asset or checksum != _digest(_json(record))
                or not isinstance(previous, dict) or not kept <= previous.keys()
                or not all(_family(n) for n in kept)
                or asset.lower() + ".vmdl" not in previous
                or not (asset.lower() + ".smd" in previous or all(asset.lower() + ext in previous
                                                                  for ext in (".obj", ".mtl")))):
            raise ValueError
        for name, digest in previous.items():
            if (not re.fullmatch(r"[a-f0-9]{64}", digest)
                    or not (_family(name) or re.fullmatch(asset.lower() + r"(?:_far\d+)?\.(?:smd|obj|mtl|vmdl)", name))):
                raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise _conflict(f"{MANIFEST} is edited, damaged or belongs to a different asset") from None
    return {**previous, MANIFEST: _digest(raw)}, kept


def _write(folder, files, doc):
    """Preflight all old and new paths before moving anything, including paths omitted by a revision."""
    previous, kept = _previous(folder, doc["asset"])
    families = {_family(name) for name in kept}
    current = {}
    names = files.keys() | previous.keys()
    if folder.is_dir():
        for entry in folder.iterdir():
            if entry.name.casefold() in names and entry.name not in names:
                raise _conflict(f"{entry.name} uses different case from a generated source")
    for name in sorted(names):
        path = folder / name
        _check_path(path, file=True)
        if name not in previous:
            if path.exists():
                raise _conflict(f"{name} already belongs to the project")
            continue
        if not path.exists():
            raise _conflict(f"{name} from the previous export is missing")
        with path.open("rb") as f:
            current[name] = hashlib.file_digest(f, "sha256").hexdigest()
        if current[name] != previous[name]:
            family = _family(name)
            if not family:
                raise _conflict(f"{name} has local edits")
            families.add(family)
    # Keep whole edited materials, including any maps the new revision would otherwise remove.
    kept = {n for n in previous if _family(n) in families}
    incoming = {n: data for n, data in files.items() if _family(n) not in families}
    doc["preserved"] = sorted(kept)
    doc["files"] = {**{n: current[n] for n in kept}, **{n: _digest(data) for n, data in incoming.items()}}
    incoming[MANIFEST] = _json({**doc, "manifest_sha256": _digest(_json(doc))})
    unchanged = {name for name, data in incoming.items() if current.get(name) == _digest(data)}
    pending = {n: data for n, data in incoming.items() if n not in unchanged}
    replace = {n: digest for n, digest in previous.items() if n not in kept | unchanged}
    if pending or replace:
        publish(folder, pending, replace, doc["asset"])


def export(source, out):
    """The asset lock pins the source generation. The destination lock protects cooperating exporters."""
    if not str(source).strip() or not str(out).strip():
        raise GreenwareError("BAD_ARGUMENT", "an s&box path is empty",
                             "give the bundle folder with --sbox and the local Assets root with --out")
    with open_bundle(source, runtime=True) as bundle:
        try:
            files, doc = _sources(bundle)
        except (LookupError, ValueError, TypeError, ArithmeticError, AttributeError):
            raise bad_bundle("invalid s&box material, mesh or attachment data") from None
        try:
            target = _target(bundle, out)
            with bundle_session(target) as folder:
                if _target(bundle, out) != folder:
                    raise _conflict("the destination changed while waiting to export")
                _write(folder, files, doc)
        except (OSError, RuntimeError, ValueError):
            raise GreenwareError("IMPORTER_WRITE_FAILED", "could not publish the local ModelDoc sources",
                                 "close files in use and choose a writable local Assets folder") from None
    return {"asset": bundle.asset, "bundle_generation": bundle.generation, "manifest": shown(folder / MANIFEST),
            "model": shown(folder / Path(doc["model"]).name), "triangles": [l["triangles"] for l in doc["levels"]],
            "skipped": doc["skipped"], "preserved": doc["preserved"]}
