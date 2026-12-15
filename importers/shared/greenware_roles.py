"""What an importer names a role's material, in engines where every import shares one material per name (Blender's
materials, Unreal's role instances). Standard library only.

A role is a name of letters, digits, `_` and `-`. Its one-sided material is named for the role itself, and its
two-sided one adds `_TwoSided`: `leaf` and `leaf_TwoSided`. A one-sided role that itself ends in `_TwoSided` or
`_OneSided`, ignoring case, gets `_OneSided` added, so the role `leaf_TwoSided` is `leaf_TwoSided_OneSided`.

So two requests share a name only if they are the same role asking for the same sidedness, and two names that
differ only in case belong to roles that differ only in case. Unreal ignores case in names, so the importer
refuses such a pair there rather than sharing one material.

"""
from __future__ import annotations

import hashlib
import json
import re

TWO_SIDED = "_TwoSided"
ONE_SIDED = "_OneSided"
_RESERVED = (TWO_SIDED.casefold(), ONE_SIDED.casefold())


def role_material_name(role: str, two_sided: bool) -> str:
    """The material a role draws with, for one sidedness."""
    if two_sided:
        return role + TWO_SIDED
    if role.casefold().endswith(_RESERVED):
        return role + ONE_SIDED
    return role


def texture_bytes(glb, tex_info):
    tex = glb.json["textures"][tex_info["index"]]
    img_def = glb.json["images"][tex["source"]]
    view = glb.json["bufferViews"][img_def["bufferView"]]
    start = view.get("byteOffset", 0)
    return glb.bin[start:start + view["byteLength"]]


def look_key(glb, gl):
    """Compare the authored defaults, never the nodes that an artist might have edited."""
    values = {k: v for k, v in gl.items() if k not in ("name", "extras")}
    pbr = dict(values.get("pbrMetallicRoughness", {}))
    for name in ("baseColorTexture", "metallicRoughnessTexture"):
        if name in pbr:
            pbr[name] = hashlib.sha256(texture_bytes(glb, pbr[name])).hexdigest()
    values["pbrMetallicRoughness"] = pbr
    # A slot can move when a new material precedes it. Compare the image
    # bytes together with the native scale, strength and UV selection.
    for name in ("normalTexture", "occlusionTexture"):
        if name in values:
            info = values[name]
            values[name] = {**info, "index": hashlib.sha256(texture_bytes(glb, info)).hexdigest()}
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode("utf8")).hexdigest()



def gltf_role(material: dict, slot: str) -> str:
    """The original resource role for a separately named slot, or the old material name."""
    extras = material.get("extras")
    if not isinstance(extras, dict) or "greenware_role" not in extras:
        return slot
    role = extras["greenware_role"]
    if not isinstance(role, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", role):
        raise ValueError(f"slot {slot!r} has an invalid Greenware material role")
    return role
