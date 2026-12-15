"""Compare a receipt with the bundle it came from. Each mismatch names its field and both values."""
from __future__ import annotations

import json
import os
import re

import numpy as np

from greenware.bundle.read import Bundle
from greenware.errors import GreenwareError
from greenware.matrix.engines import FRAMES

TOLERANCE_M = 1e-4  # 0.1 mm, the fingerprint's own rounding of positions
# The view each importer turns the sidecar's pixel rule into switch sizes for (a proposal): 1080 lines, a 60
# degree vertical field of view. Screen-size engines (Unreal, Unity) need only the lines; distances need both.
VIEW = {"lines": 1080, "fov_deg": 60.0}
SWITCH_TOLERANCE = 1e-4  # relative, on each switch distance
AXES_TOLERANCE = 1e-5  # an attachment point's axes, unit vectors, compared element by element


def compare(engine: str, receipt: dict, bundle: Bundle, roles: dict[str, str] | None = None) -> tuple[list[str], dict]:
    """(mismatches, checks): each mismatch names its field; checks are the measured numbers. `roles`: the list of
    materials by role the engine's project was given, as matrix's `roles=` takes it; None reads
    GREENWARE_MATRIX_ROLES (asked_roles), as before M2-08."""
    out: list[str] = []
    side = bundle.sidecar
    if receipt.get("asset") != bundle.asset:
        out.append(f"asset: {receipt.get('asset')!r}, expected {bundle.asset!r}")
    want = [(i, lv["triangles"]) for i, lv in enumerate(side["levels"])]
    got = [(lv["level"], lv["triangles"]) for lv in receipt.get("levels", [])]
    if got != want:
        out.append(f"levels and triangles: {got}, expected {want}")
    for lv in receipt.get("levels", []):
        i = lv["level"]
        if i < len(bundle.levels):
            expected = sorted({p.material for p in bundle.levels[i][1]})
            if sorted(lv.get("materials", [])) != expected:
                out.append(f"level {i} materials: {sorted(lv.get('materials', []))}, expected {expected}")
    frame = FRAMES[engine]
    b = receipt.get("bounds")
    if b:
        lo, hi = frame.bounds_to_program(b["min"], b["max"])
        elo, ehi = bundle.bounds(0)
        worst = float(max(np.abs(lo - elo).max(), np.abs(hi - ehi).max()))
        if worst > TOLERANCE_M:
            out.append(f"bounds (program frame, m): {np.round(lo, 5).tolist()} to {np.round(hi, 5).tolist()}, "
                       f"expected {np.round(elo, 5).tolist()} to {np.round(ehi, 5).tolist()} "
                       f"(off by {worst * 1000:.2f} mm)")
    else:
        out.append("bounds: missing from the receipt")
    if not receipt.get("picture"):
        out.append("picture: missing from the receipt")
    variant_errors = {}
    requested = asked_roles() if roles is None else roles
    if engine == "unreal":
        bound_mismatches, bound_checks = compare_bound(receipt, bundle, engine, requested,
                                                       variant_errors=variant_errors)
    else:
        bound_mismatches, bound_checks = compare_bound(receipt, bundle, engine, requested)
    mine = set(bound_checks)  # the slots drawing with the project's own material, whose look is the project's (M1-12)
    want_two = sorted(m for m, d in bundle.sidecar.get("materials", {}).items() if d.get("two_sided") and m not in mine)
    if "two_sided" not in receipt:
        if want_two:  # every importer reports it; a receipt that says nothing fails where it counts
            out.append("two-sided materials: missing from the receipt")
    elif not isinstance(receipt["two_sided"], list) or not all(isinstance(m, str) for m in receipt["two_sided"]):
        out.append(f"two-sided materials: {receipt['two_sided']!r} is not a list of material names")
    elif (both := sorted(m for m in receipt["two_sided"] if m not in mine)) != want_two:
        out.append(f"two-sided materials: {both}, expected {want_two}")
    if engine == "three":
        out += _plain(receipt.get("plain"), bundle, frame)
    from greenware.matrix.corners import compare_corners

    corner_mismatches, checks = compare_corners(engine, receipt, bundle)
    out += bound_mismatches
    if bound_checks:
        checks["bound"] = bound_checks
    material_mismatches, material_checks = compare_materials(receipt, bundle, mine)
    # Unreal names each variant after its settings. Keep the exact identity
    # failure, but report a changed setting once, by its field and both values.
    if variant_errors:
        checks["variant_mismatches"] = variant_errors
        for slot, detail in variant_errors.items():
            if not any(m.startswith(f"material {slot}: ") for m in material_mismatches):
                out.append(detail)
    out += material_mismatches
    if material_checks:
        checks["materials"] = material_checks
    socket_mismatches, socket_checks = compare_sockets(engine, receipt, bundle)
    if socket_checks:
        checks["sockets"] = socket_checks
    joint_mismatches, joint_checks = compare_joints(engine, receipt, bundle)
    if joint_checks:
        checks["joints"] = joint_checks
    switch_mismatches, switch_checks = compare_switch(engine, receipt, bundle)
    if switch_checks:
        checks["switch"] = switch_checks
    collision_mismatches, collision_checks = compare_collision(engine, receipt, bundle)
    if collision_checks:
        checks["collision"] = collision_checks
    gameplay_mismatches, gameplay_checks = compare_gameplay(engine, receipt, bundle)
    if gameplay_checks:
        checks["gameplay"] = gameplay_checks
    from greenware.matrix.names import compare_names
    from greenware.matrix.skin import compare_skin

    name_mismatches, name_checks = compare_names(engine, receipt, bundle)
    checks["names"] = name_checks

    skin_mismatches, skin_checks = compare_skin(engine, receipt, bundle)
    if skin_checks:
        checks["skin"] = skin_checks
    from greenware.matrix.slots import compare_slots

    slot_mismatches, slot_checks = compare_slots(engine, receipt, bundle)
    if slot_checks:
        checks["slots"] = slot_checks
    return (out + corner_mismatches + socket_mismatches + joint_mismatches + switch_mismatches
            + collision_mismatches + gameplay_mismatches + skin_mismatches + slot_mismatches + name_mismatches), checks


# --- M1-04: material settings as the engine holds them -------------------------------------------------------

# Engines hold factors as 32-bit floats, and some keep colours in sRGB and turn them back: 1e-3 is well under one
# step of an 8-bit colour (1/255), so a real change shows and the round trip does not.
FACTOR_TOLERANCE = 1e-3
AUTHORED_KEYS = ("base_color", "metallic", "roughness", "alpha_mode", "alpha_cutoff", "base_map_sha256",
                 "mr_map_sha256", "normal_map_sha256", "occlusion_map_sha256", "glow", "glow_strength")
MATERIAL_FIELDS = ("metallic", "roughness", "alpha_mode", "alpha_cutoff", "base_map", "mr_map", "base_color",
                   "base_map_size", "mr_map_size", "normal_map", "normal_scale", "normal_map_size",
                   "occlusion_map", "occlusion_strength", "occlusion_map_size")


def _png_size(png: bytes | None) -> list[int] | None:
    """A PNG's width and height, from its header."""
    if not png or len(png) < 24 or png[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return [int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")]


def expected_materials(bundle: Bundle) -> dict[str, dict]:
    """Each authored material's settings, as the bundle's GLB holds them (with glTF's defaults filled in). Only
    materials the program authored: a role's default look is the project's to replace."""
    from greenware.bundle.glb import read_glow

    authored = {m for m, d in bundle.sidecar.get("materials", {}).items()
                if isinstance(d, dict) and any(k in d for k in AUTHORED_KEYS)}
    want: dict[str, dict] = {}
    for doc, prims in bundle.levels:
        for gl in doc.get("materials", []):
            name = gl.get("name")
            if name not in authored or name in want:
                continue
            pbr = gl.get("pbrMetallicRoughness", {})
            mode = gl.get("alphaMode", "OPAQUE")
            e = {"metallic": float(pbr.get("metallicFactor", 1.0)), "roughness": float(pbr.get("roughnessFactor", 1.0)),
                 "alpha_mode": mode, "base_map": "baseColorTexture" in pbr,
                 "mr_map": "metallicRoughnessTexture" in pbr,
                 "base_color": [float(c) for c in pbr.get("baseColorFactor", [1.0, 1.0, 1.0, 1.0])]}
            if mode == "MASK":
                e["alpha_cutoff"] = float(gl.get("alphaCutoff", 0.5))
            p = next((p for p in prims if p.material == name), None)
            if p is not None:
                if e["base_map"]:
                    e["base_map_size"] = _png_size(p.base_image)
                if e["mr_map"]:
                    e["mr_map_size"] = _png_size(p.mr_image)
            for kind, factor in (("normal", "scale"), ("occlusion", "strength")):
                ref = gl.get(kind + "Texture")
                if ref is not None:
                    e[kind + "_map"] = True
                    e[kind + "_" + factor] = float(ref.get(factor, 1.))
                    if p is not None:
                        e[kind + "_map_size"] = _png_size(getattr(p, kind + "_image"))
            e.update(read_glow(gl))
            want[name] = e
    return want


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def _field_off(field: str, got, want) -> tuple[str | None, float]:
    """Why one field differs (None if it matches), and how far off a number is."""
    if field in ("metallic", "roughness", "alpha_cutoff", "normal_scale", "occlusion_strength"):
        if not _number(got):
            return f"{got!r}, expected {want:g}", float("inf")
        off = abs(float(got) - want)
        return (f"{float(got):.4g}, expected {want:.4g}" if off > FACTOR_TOLERANCE else None), off
    if field == "base_color":
        # Four numbers, or three where an engine keeps no alpha in the colour (then alpha is not compared).
        if not isinstance(got, list) or len(got) not in (3, 4) or not all(_number(c) for c in got):
            return f"{got!r} is not three or four numbers", float("inf")
        off = max(abs(float(g) - w) for g, w in zip(got, want))
        shown = [round(float(c), 4) for c in got]
        return (f"{shown}, expected {[round(c, 4) for c in want[:len(got)]]}" if off > FACTOR_TOLERANCE
                else None), off
    if field in ("base_map", "mr_map", "normal_map", "occlusion_map"):
        if got is not True and got is not False:
            return f"{got!r} is not true or false", 0.0
        words = {True: "bound", False: "not bound"}
        return (f"{words[got]}, expected {words[want]}" if got != want else None), 0.0
    if field in ("base_map_size", "mr_map_size", "normal_map_size", "occlusion_map_size"):
        return (f"{got!r} pixels, expected {want!r}" if got != want else None), 0.0
    return (f"{got!r}, expected {want!r}" if got != want else None), 0.0


def role_material_name(role: str, two_sided: bool) -> str:
    """The name a project maps a role by, as importers/shared/greenware_roles.py gives it (tests/test_role_bindings.py
    holds the two to one rule)."""
    if two_sided:
        return role + "_TwoSided"
    return role + "_OneSided" if role.casefold().endswith(("_twosided", "_onesided")) else role


def slot_role_names(bundle: Bundle) -> dict[str, str]:
    """Each slot's role name, from the GLBs' own materials: the role, with `_TwoSided` where both faces draw."""
    out: dict[str, str] = {}
    for doc, _ in bundle.levels:
        for gl in doc.get("materials", []):
            extras = gl.get("extras") if isinstance(gl.get("extras"), dict) else {}
            out.setdefault(gl["name"], role_material_name(extras.get("greenware_role", gl["name"]),
                                                          bool(gl.get("doubleSided"))))
    return out


ROLES_ASKED = "GREENWARE_MATRIX_ROLES"


def checked_roles(roles) -> dict[str, str]:
    """matrix's `roles=`: refused, before any engine starts, unless it is a table of role names and materials."""
    if not isinstance(roles, dict) or not all(isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip()
                                              for k, v in roles.items()):
        raise GreenwareError("BAD_ARGUMENT", f"roles is {str(roles)[:200]}, not a table of role names and materials",
                             'give the list the project was given, such as roles={"metal": "res://metal.tres"}, or '
                             "leave roles out for a project with no list")
    return dict(roles)


def asked_roles() -> dict[str, str] | None:
    """The list of materials by role the matrix's engine projects were given, or None for none (the ordinary matrix):
    JSON {role name: the material as the engine names it}, in GREENWARE_MATRIX_ROLES. Blender's is its name alone.
    matrix's own `roles=` argument (M2-08, a proposal) does the same in every route, and wins where both are given."""
    text = os.environ.get(ROLES_ASKED)
    if not text:
        return None
    try:
        roles = json.loads(text)
    except ValueError:
        roles = None
    if not isinstance(roles, dict) or not all(isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip()
                                              for k, v in roles.items()):
        raise GreenwareError("BAD_ARGUMENT", f"{ROLES_ASKED} is {text[:200]!r}, not a JSON object of role names and "
                             "materials", f'set it to the list the project was given, such as {{"metal": '
                             f'"res://metal.tres"}}, or unset it for a project with no list')
    return roles


def _key(engine: str | None, material_id: str) -> str:
    return material_id.split(" #")[0] if engine == "blender" else material_id  # Blender's id adds this session's own


def _variant_look(bundle, slot):
    """The same digest as greenware_roles.look_key, from the bundle's own decoded images."""
    import hashlib

    for doc, primitives in bundle.levels:
        gl = next((m for m in doc["materials"] if m["name"] == slot), None)
        if gl is None:
            continue
        values = {k: v for k, v in gl.items() if k not in ("name", "extras")}
        pbr = dict(values.get("pbrMetallicRoughness", {}))
        part = next(p for p in primitives if p.material == slot)
        for key, data in [("baseColorTexture", part.base_image), ("metallicRoughnessTexture", part.mr_image)]:
            if key in pbr:
                pbr[key] = hashlib.sha256(data).hexdigest()
        for key, field in (("normalTexture", "normal_image"), ("occlusionTexture", "occlusion_image")):
            if key in values:
                values[key] = {**values[key], "index": hashlib.sha256(getattr(part, field)).hexdigest()}
        values["pbrMetallicRoughness"] = pbr
        return hashlib.sha256(json.dumps(values, sort_keys=True).encode("utf8")).hexdigest()[:24]
    return None


def _own(engine: str | None, slot: str, name: str, material_id, bundle=None) -> bool:
    """Greenware's own material for a slot of a role name, by its id, wherever the id names it: Unreal's is the shared
    instance named for the role, and Blender's the material named for it (with Blender's .001 where a library holds
    the name too); Unity's and Godot's are the GLB's own, named for the slot. three.js's is a uuid alone."""
    if not isinstance(material_id, str) or not material_id:
        return False
    if engine == "unreal":
        parent = "/Game/Greenware/Roles"
        if bundle is not None and material_id.startswith(parent + "/Variants/"):
            key = _variant_look(bundle, slot)
            if key is None:
                return False
            parent += f"/Variants/{key}"
        return material_id == f"{parent}/MI_{name}.MI_{name}"
    if engine == "blender":
        return re.fullmatch(re.escape(name) + r"(\.\d{3})?", material_id.split(" #")[0]) is not None
    if engine in ("unity", "godot"):
        return material_id.rsplit(" #", 1)[0] == slot
    return True


def compare_bound(receipt: dict, bundle: Bundle, engine: str | None = None,
                  roles: dict[str, str] | None = None, *, variant_errors: dict | None = None) -> tuple[list[str], dict]:
    """What each slot draws with, against the list of materials by role its project was given (M1-12; `roles`, as
    asked_roles gives it). A slot whose role name is on the list draws with that material, and nothing else; any other
    slot draws with Greenware's own, whatever the project holds. The receipt gives `bound`, each slot's materials over
    the levels ({"id", "from": "project" or "greenware"}), and `role_list`, the list as the engine read it from the
    project ({role name: id}), which must agree. Returns (mismatches, the slots proved to draw with their listed
    material, by id). A receipt without `bound` passes where no list was given: M2-08 will ask for it."""
    roles = roles or {}
    got = receipt.get("bound")
    if got is None:
        return ([f"bound materials: missing from the receipt, with {sorted(roles)} listed"] if roles else []), {}
    listed = receipt.get("role_list", {})
    ok = isinstance(got, dict) and all(isinstance(v, list) and all(isinstance(d, dict) for d in v) for v in got.values())
    if not ok or not isinstance(listed, dict):
        return [f"bound materials: {got!r} with the role list {listed!r} is not a list of materials for each slot "
                "and a list of the project's materials by role"], {}
    taken = {_key(engine, i) for i in list(listed.values()) + list(roles.values()) if isinstance(i, str)}
    out: list[str] = []
    mine: dict[str, str] = {}
    for slot, name in sorted(slot_role_names(bundle).items()):
        drawn = got.get(slot) or []
        if name in roles:
            d = drawn[0] if len(drawn) == 1 else {}
            if (d.get("from") == "project" and isinstance(d.get("id"), str) and d["id"].strip()
                    and _key(engine, d["id"]).strip() and _key(engine, d["id"]) == roles[name]
                    and listed.get(name) == d["id"]):
                mine[slot] = d["id"]
            else:
                out.append(f"bound materials: {slot} draws with {drawn}, but its project's list gives {roles[name]!r} "
                           f"for {name} (the project holds {listed.get(name)!r})")
        elif not drawn or not all(d.get("from") == "greenware" and _own(engine, slot, name, d.get("id"), bundle)
                                  and _key(engine, d["id"]) not in taken for d in drawn):
            if engine == "unreal" and variant_errors is not None and len(drawn) == 1:
                item = drawn[0]
                path = item.get("id")
                leaf = f"MI_{name}.MI_{name}"
                if (isinstance(path, str) and item.get("from") == "greenware" and path not in taken
                        and re.fullmatch(r"/Game/Greenware/Roles/Variants/[0-9a-f]{24}/" + re.escape(leaf), path)):
                    key = _variant_look(bundle, slot)
                    if key:
                        variant_errors[slot] = (f"bound materials: {slot} draws with {path}, expected "
                                                f"/Game/Greenware/Roles/Variants/{key}/{leaf}")
                        continue
            out.append(f"bound materials: {slot} draws with {drawn}, but no material is listed for {name}, so it "
                       "draws with Greenware's own")
    return out, mine


def _glow_readback(name: str, expected: dict, actual: dict, out: list[str]) -> dict:
    """Require the emission that the engine actually draws. Some shaders store only the product."""
    colour, strength = expected["glow"], expected["glow_strength"]
    combined = "emission" in actual
    target = {"emission": [v * strength for v in colour]} if combined else {
        "glow": colour, "glow_strength": strength}
    values = {}
    for field, wanted in target.items():
        v = actual.get(field)
        if field == "glow_strength":
            rows = [(v, wanted)]
        elif isinstance(v, list) and len(v) == 3:
            rows = zip(v, wanted)
        else:
            out.append(f"material {name}: {field} needs three linear channels, got {v!r}")
            continue
        if not all(_number(g) and 0 <= g <= 3.4028234663852886e38
                   and abs(g - w) <= max(FACTOR_TOLERANCE, w * 1.e-5) for g, w in rows):
            out.append(f"material {name}: {field} {v!r}, expected {wanted!r}")
        else:
            values[field] = v
    if "emission" in values:
        # A black source has no observable multiplier in a combined HDR colour.
        values["glow_strength"] = max(values["emission"]) / max(colour) if max(colour) else None
        values["read_as"] = "combined linear emission"
    elif "glow" in values and "glow_strength" in values:
        for i, (c, channel) in enumerate(zip(values["glow"], colour)):
            seen = c * values["glow_strength"]
            wanted = channel * strength
            if abs(seen - wanted) > max(FACTOR_TOLERANCE, wanted * 1.e-5):
                out.append(f"material {name}: emission channel {i} is {seen:.6g}, expected {wanted:.6g}")
    return values


def compare_materials(receipt: dict, bundle: Bundle, mine=frozenset()) -> tuple[list[str], dict]:
    """Each authored material's settings as the engine read them from its own material, against the bundle's
    GLB: metal and roughness, alpha mode and cut-off, base colour, and whether a base-colour picture and a
    metal-and-roughness picture are bound (and their sizes, where the engine gives them). The slots in `mine` draw
    with the project's own materials instead, so they are left out. A field the engine
    cannot report sits in that material's `not_read`, with a reason, and is listed in the checks instead."""
    want = {name: e for name, e in expected_materials(bundle).items() if name not in mine}
    if not want:
        return [], {}
    got = receipt.get("materials")
    if got is None:  # every importer reports it; a receipt that says nothing fails where it counts
        return [f"materials: missing from the receipt (the bundle authors {sorted(want)})"], {}
    if not isinstance(got, dict) or not all(isinstance(v, dict) for v in got.values()):
        return [f"materials: {got!r} is not a table of materials by name"], {}
    out: list[str] = []
    not_read: dict[str, dict] = {}
    glow = {}
    worst = 0.0
    for name, w in sorted(want.items()):
        e = got.get(name)
        if e is None:
            out.append(f"material {name}: missing from the receipt's materials")
            continue
        # Old readers omit absent maps. A positive readback after a
        # revision removed a texture is evidence that the old binding survived.
        for detail in ("normal_map", "occlusion_map"):
            if detail not in w and detail in e and e[detail] is not False:
                out.append(f"material {name}: unexpected {detail} binding {e[detail]!r}")
        if "glow" in w:
            glow[name] = _glow_readback(name, w, e, out)
        elif "glow" in e or "emission" in e:
            # A removed declaration must not leave yesterday's light behind. An unlit
            # native material may still expose its default multiplier or colour.
            seen = e.get("emission", e.get("glow"))
            strength = 1 if "emission" in e else e.get("glow_strength")
            if not (isinstance(seen, list) and len(seen) == 3 and _number(strength)
                    and all(_number(c) and abs(c * strength) <= FACTOR_TOLERANCE for c in seen)):
                out.append(f"material {name}: unexpected emission {seen!r} at strength {strength!r}")
        skipped = e.get("not_read") or {}
        if not isinstance(skipped, dict):
            out.append(f"material {name}: not_read {skipped!r} is not a table of field and reason")
            skipped = {}
        # A material none of whose settings could be read was not checked at all: that is a mismatch, not a pass.
        settings = [f for f in MATERIAL_FIELDS if f in w and not f.endswith("_size")]
        if settings and all(f in skipped for f in settings):
            out.append(f"material {name}: no setting could be read from the engine ({skipped[settings[0]]})")
        for field in MATERIAL_FIELDS:
            if field not in w:
                continue
            if field in skipped:
                not_read.setdefault(name, {})[field] = str(skipped[field])
                continue
            if field not in e:
                if field.endswith("_size"):  # sizes are optional: an engine gives them where it is cheap
                    continue
                out.append(f"material {name}: {field} missing from the receipt")
                continue
            why, off = _field_off(field, e[field], w[field])
            if field in ("metallic", "roughness", "alpha_cutoff", "normal_scale", "occlusion_strength", "base_color"):
                worst = max(worst, off)
            if why:
                out.append(f"material {name}: {field} {why}")
    checks = {"checked": sorted(want), "worst_factor_off": worst if worst != float("inf") else None}
    if glow:
        checks["glow"] = glow
    if not_read:
        checks["not_read"] = not_read
    return out, checks


def switch_distances(sidecar: dict) -> list[float]:
    """Where each level hands over to the next, in metres, at VIEW: where its detail draws 1.5 pixels."""
    focal = VIEW["lines"] / 2 / np.tan(np.radians(VIEW["fov_deg"] / 2))  # pixels per metre at 1 m
    px = sidecar["switch"]["detail_px"]
    return [float(lv["detail_m"] * focal / px) for lv in sidecar["levels"][:-1]]


def _skin_spheres(sw, bundle, want, half):
    """A skeletal mesh in Unreal encloses its whole rest box. Each separate garment has its own box."""
    out = []
    pieces = {}
    for part, pos, _ in bundle.at_rest(0):
        pieces.setdefault(part.swap_slot, []).append(pos)
    slots = sw.get("slots", {})
    if not isinstance(slots, dict) or set(slots) != set(pieces) - {None}:
        return ["switch: the skinned slot meshes do not match the bundle"]
    for name, chunks in pieces.items():
        xyz = np.concatenate(chunks)
        expected = float(np.linalg.norm(np.ptp(xyz, axis=0)) / 2)
        settings = sw if name is None else slots[name]
        radius = float(settings.get("sphere_radius_cm", 0.0)) / 100
        if not np.isfinite(radius) or abs(radius - expected) > TOLERANCE_M:
            out.append(f"switch: {name or 'body'} bounds sphere's radius is {radius:.5f} m, "
                       f"expected half the rest box's diagonal, {expected:.5f} m")
        if name is not None:
            sizes = settings.get("values", [])
            if len(sizes) != len(want) or any(
                not np.isfinite(size) or size <= 0 or abs(radius / (size * half * d) - 1) > SWITCH_TOLERANCE
                for size, d in zip(sizes, want)
            ):
                out.append(f"switch: slot {name} changes at a different distance")
    return out


def compare_switch(engine: str, receipt: dict, bundle: Bundle) -> tuple[list[str], dict]:
    """Every engine's switch values, turned back into distances at VIEW, against the sidecar's rule: one
    distance per hand-over, the same in every engine."""
    side = bundle.sidecar
    want = switch_distances(side)
    if not want:
        return [], {}
    sw = receipt.get("switch")
    if not isinstance(sw, dict) or not isinstance(sw.get("values"), list):
        return ["switch: missing from the receipt"], {}
    out: list[str] = []
    if sw.get("view") != VIEW:
        out.append(f"switch: the view is {sw.get('view')}, expected {VIEW}")
    half = np.tan(np.radians(VIEW["fov_deg"] / 2))
    unit, values = sw.get("unit"), [float(v) for v in sw["values"]]
    lo, hi = bundle.bounds(0)
    if unit == "distance_m":
        got = values
    elif unit == "screen_size":  # Unreal: the bounds sphere's diameter over the screen's height
        from greenware.matrix.corners import bundle_corners

        r = float(sw.get("sphere_radius_cm", 0.0)) / 100.0
        if bundle.skin is not None:
            out.extend(_skin_spheres(sw, bundle, want, half))
        else:
            # Unreal's static mesh sphere ends at the farthest vertex.
            reach = float(np.linalg.norm(bundle_corners(bundle, 0).position - (lo + hi) / 2, axis=1).max())
            if abs(r - reach) > TOLERANCE_M:
                out.append(f"switch: the bounds sphere's radius is {r:.5f} m, expected level 0's farthest vertex from "
                           f"its box's centre, {reach:.5f} m")
        got = [float(r / (s * half)) if s > 0 else float("inf") for s in values]
    elif unit == "relative_height":  # Unity: the LODGroup's size over the screen's height
        size = float(sw.get("size_m", 0.0))
        if abs(size - float((hi - lo).max())) > TOLERANCE_M:
            out.append(f"switch: the level group's size is {size:.5f} m, expected the bounds' largest side, "
                       f"{float((hi - lo).max()):.5f} m")
        got = [float(size / (2 * h * half)) if h > 0 else float("inf") for h in values]
    else:
        return out + [f"switch: unit {unit!r} is none of distance_m, screen_size or relative_height"], {}
    if len(got) != len(want):
        out.append(f"switch: {len(got)} hand-overs, expected {len(want)}")
    worst = 0.0
    for k, (g, w) in enumerate(zip(got, want)):
        off = abs(g - w) / w
        worst = max(worst, float(off))
        if off > SWITCH_TOLERANCE:
            out.append(f"switch: level {k} hands over to {k + 1} at {g:.4f} m, expected {w:.4f} m")
    for m in sw.get("measured", []):
        k = sum(m["distance_m"] > w for w in want)  # the level the rule shows at that distance
        if m.get("level") != k:
            out.append(f"switch: at {m['distance_m']:.4f} m the engine shows level {m.get('level')}, expected {k}")
    checks = {"unit": unit, "distances_m": [round(g, 4) for g in got], "expected_m": [round(w, 4) for w in want],
              "worst_relative": worst, "measured": len(sw.get("measured", []))}
    for k in ("lod_bias", "distance_scale"):
        if k in sw:
            checks[k] = sw[k]
    return out, checks


def _limits_match(got, want) -> bool:
    return (isinstance(got, list) and len(got) == 2 and all(isinstance(x, (int, float)) for x in got)
            and all(abs(g - w) <= 1e-6 * max(1.0, abs(w)) for g, w in zip(got, want)))


def _frame_off(engine: str, got: dict, want: np.ndarray) -> tuple[float, float]:
    """How far an engine's attachment point is from the bundle's: its place (metres, the largest of the three
    axes' differences) and its axes (the largest element's difference), back in the program frame. The engine
    gives its place and its own x, y and z axes as unit vectors in its frame; an engine's frame is the
    program's under a signed permutation A (and a scale), so a frame R there is A R A^T here."""
    frame = FRAMES[engine]
    place = frame.to_program(np.asarray([got["position"]], dtype=np.float64))[0]
    axes = np.asarray(got["axes"], dtype=np.float64)
    if axes.shape != (3, 3) or not np.isfinite(axes).all() or not np.isfinite(place).all():
        raise ValueError("not a frame")
    turned = frame.axes.T @ axes.T @ frame.axes
    return float(np.abs(place - want[:3, 3]).max()), float(np.abs(turned - want[:3, :3]).max())


def _sockets_off(engine: str, got, frames: dict, label: str) -> tuple[list[str], float, float]:
    """Each attachment point an engine reports against the bundle's frames: (mismatches, worst place in metres,
    worst axis element)."""
    if not isinstance(got, list) or not all(isinstance(s, dict) for s in got):
        return [f"{label}: {got!r} is not a list of attachment points"], float("inf"), float("inf")
    out: list[str] = []
    by_name = {s.get("name"): s for s in got}
    extra = sorted(str(n) for n in set(by_name) - set(frames))
    if extra:
        out.append(f"{label}: {extra} are not in the bundle")
    worst_m, worst_axes = 0.0, 0.0
    for name, want in frames.items():
        e = by_name.get(name)
        if e is None:
            out.append(f"{label}: {name} missing from the engine")
            continue
        try:
            d, a = _frame_off(engine, e, want)
        except (KeyError, TypeError, ValueError):
            out.append(f"{label}: {name} is not a frame: {e!r}")
            worst_m = worst_axes = float("inf")
            continue
        worst_m, worst_axes = max(worst_m, d), max(worst_axes, a)
        if not d <= TOLERANCE_M:
            out.append(f"{label}: {name} off by {d * 1000:.2f} mm in the program frame")
        if not a <= AXES_TOLERANCE:
            out.append(f"{label}: {name} turned off by {a:.2g} in its axes")
    return out, worst_m, worst_axes


def compare_sockets(engine: str, receipt: dict, bundle: Bundle) -> tuple[list[str], dict]:
    """Each attachment point as the engine holds it, at rest: its name (socket_<name>), the node it rides in, its
    place within 0.1 mm and its axes within 1e-5. Returns (mismatches, checks)."""
    from greenware.matrix.corners import socket_frames

    want = bundle.sidecar.get("attachments", [])
    got = receipt.get("sockets")
    if not want:
        return ([f"sockets: the engine reports {len(got)}, the bundle has none"] if got else []), {}
    out, worst_m, worst_axes = _sockets_off(engine, got, socket_frames(bundle), "socket")
    if isinstance(got, list):
        by_name = {s.get("name"): s for s in got if isinstance(s, dict)}
        for a in want:
            e = by_name.get(a["node"])
            if e is not None and e.get("parent") != a["parent"]:
                out.append(f"socket {a['node']}: rides in {e.get('parent')!r}, expected {a['parent']!r}")
    types = sorted({str(s.get("type")) for s in got if isinstance(s, dict)}) if isinstance(got, list) else []
    return out, {"sockets": len(want), "position_worst_mm": round(worst_m * 1000, 4), "axes_worst": worst_axes,
                 "types": types}


def compare_joints(engine: str, receipt: dict, bundle: Bundle) -> tuple[list[str], dict]:
    """Each joint as the engine holds it: its node, parent node, kind and limits, its pivot within 0.1 mm, and,
    moved to each limit by the engine from what the importer stored, its node and the nodes on it landing
    where the bundle says, corner by corner. Returns (mismatches, checks)."""
    from greenware.matrix.corners import candidates, engine_corners, joint_move, moved_corners, socket_frames, subtree

    want = bundle.sidecar.get("joints", [])
    got = receipt.get("joints")
    if not want:
        return ([f"joints: the engine reports {len(got)}, the bundle has none"] if got else []), {}
    if not isinstance(got, list) or not all(isinstance(j, dict) for j in got):
        return [f"joints: {got!r} is not a list of joints"], {}
    out: list[str] = []
    frame = FRAMES[engine]
    by_node = {j.get("node"): j for j in got}
    extra = sorted(str(n) for n in set(by_node) - {j["node"] for j in want})
    if extra:
        out.append(f"joints: {extra} are not in the bundle")
    pivot_worst, moved = 0.0, {}
    for j in want:
        name, e = j["node"], by_node.get(j["node"])
        if e is None:
            out.append(f"joint {name}: missing from the engine")
            continue
        if e.get("parent") != j["parent"]:
            out.append(f"joint {name}: parent {e.get('parent')!r}, expected {j['parent']!r}")
        if e.get("kind") != j["kind"]:
            out.append(f"joint {name}: kind {e.get('kind')!r}, expected {j['kind']!r}")
        if not _limits_match(e.get("limits"), j["limits"]):
            out.append(f"joint {name}: limits {e.get('limits')!r}, expected {j['limits']}")
        try:
            pivot = frame.to_program(np.asarray([e["pivot"]], dtype=np.float64))[0]
            d = float(np.abs(pivot - np.asarray(j["pivot"])).max())
        except (KeyError, TypeError, ValueError):
            out.append(f"joint {name}: pivot {e.get('pivot')!r} is not a point")
            d = float("inf")
        pivot_worst = max(pivot_worst, d)
        if not d <= TOLERANCE_M:
            out.append(f"joint {name}: pivot off by {d * 1000:.2f} mm in the program frame")
        inside = subtree(bundle.sidecar, name)
        shapes = [s for s in bundle.sidecar.get("gameplay", {}).get("collision", []) if s.get("node") in inside]
        reports, sockets_at, collision_at = {}, {}, {}
        for m in e.get("moved") or []:
            if isinstance(m, dict) and isinstance(m.get("at"), (int, float)):
                reports[float(m["at"])] = m.get("corners")
                sockets_at[float(m["at"])] = m.get("sockets")
                collision_at[float(m["at"])] = m.get("collision")
        for limit in j["limits"]:
            at = next((a for a in reports if abs(a - limit) <= 1e-6 * max(1.0, abs(limit))), None)
            if at is None or not isinstance(reports[at], dict):
                out.append(f"joint {name} at {limit:g}: no corners from the engine")
                continue
            try:
                ec = engine_corners(engine, reports[at])
            except (KeyError, TypeError, ValueError):
                out.append(f"joint {name} at {limit:g}: the corners are malformed")
                continue
            bc = moved_corners(bundle, name, limit)
            found = candidates(ec, bc)
            unmatched = sum(1 for c in found if not c)
            moved[f"{name} at {limit:g}"] = {"corners": len(found), "expected": len(bc.position),
                                             "unmatched": unmatched}
            if unmatched or len(found) != len(bc.position):
                out.append(f"joint {name} at {limit:g}: {unmatched} of {len(found)} corners land where the bundle "
                           f"has none (0.1 mm and normal); expected {len(bc.position)} corners")
            if shapes:
                xf = joint_move(bundle, name, limit)
                placed = [_move_collider(shape, xf) for shape in shapes]
                entries = collision_at[at]
                if isinstance(entries, list):
                    entries = [s for s in entries if not isinstance(s, dict) or s.get("node") in inside]
                bad, check = _compare_collision(engine, entries, placed)
                out += [f"joint {name} at {limit:g}: {problem}" for problem in bad]
                moved[f"{name} at {limit:g}"]["collision"] = check
            if bundle.sidecar.get("attachments"):  # every attachment point, so one on the wrong node shows
                bad, worst_m, _ = _sockets_off(engine, sockets_at.get(at), socket_frames(bundle, name, limit),
                                               f"joint {name} at {limit:g}: socket")
                out += bad
                moved[f"{name} at {limit:g}"]["sockets_worst_mm"] = round(worst_m * 1000, 4)
    return out, {"pivot_worst_mm": round(pivot_worst * 1000, 4) if np.isfinite(pivot_worst) else None,
                 "moved": moved}


def _plain(plain: dict | None, bundle: Bundle, frame) -> list[str]:
    """The level-0 GLB alone, in a plain viewer, shows the full asset at its true size."""
    if not plain:
        return ["plain viewer: missing from the receipt"]
    out = []
    want = bundle.sidecar["levels"][0]["triangles"]
    if plain.get("triangles") != want:
        out.append(f"plain viewer triangles: {plain.get('triangles')}, expected {want}")
    lo, hi = frame.bounds_to_program(plain["bounds"]["min"], plain["bounds"]["max"])
    elo, ehi = bundle.bounds(0)
    worst = float(max(np.abs(lo - elo).max(), np.abs(hi - ehi).max()))
    if worst > TOLERANCE_M:
        out.append(f"plain viewer bounds off by {worst * 1000:.2f} mm")
    return out


# --- M0-19: collision and gameplay data ---------------------------------------------------------------------

MASS_TOLERANCE = 1e-6  # relative: an engine may hold the mass as a 32-bit float (12.5 exactly, 3.4 not)


def shape_points(shape: dict) -> np.ndarray:
    """The program-frame points that pin a shape down: a box's eight corners, a capsule's two sphere centres,
    a hull's corners. Compared as unordered sets, since an engine's frame may flip an axis's sign."""
    if shape["shape"] == "box":
        c, axes, half = np.asarray(shape["center"]), np.asarray(shape["axes"]), np.asarray(shape["size"]) / 2
        signs = np.asarray([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], dtype=np.float64)
        return c + (signs * half) @ axes
    if shape["shape"] == "capsule":
        c, a, h = np.asarray(shape["center"]), np.asarray(shape["axis"]), shape["length"] / 2
        return np.asarray([c - h * a, c + h * a])
    return np.asarray(shape["points"], dtype=np.float64)


def _apart(got: np.ndarray, want: np.ndarray) -> float:
    """How far two point sets are apart: the furthest any point of either is from the nearest of the other."""
    if got.size == 0 or want.size == 0:
        return float("inf")
    d = np.linalg.norm(got[:, None, :] - want[None, :, :], axis=2)
    return float(max(d.min(axis=0).max(), d.min(axis=1).max()))


ENGINE_POINTS = {"box": "corners", "capsule": "ends", "hull": "points"}


def _move_collider(shape: dict, xf: np.ndarray) -> dict:
    turn = xf[:3, :3]
    out = {**shape, "center": turn @ shape["center"] + xf[:3, 3]}
    if shape["shape"] == "box":
        out["axes"] = np.asarray(shape["axes"]) @ turn.T
    else:
        out["axis"] = turn @ shape["axis"]
    return out


def compare_collision(engine: str, receipt: dict, bundle: Bundle) -> tuple[list[str], dict]:
    """Each collision shape as the engine holds it, against the sidecar's: the same group and kind, its points
    (a box's corners, a capsule's sphere centres, a hull's corners) within 0.1 mm as sets, and a capsule's
    radius within 0.1 mm, and the shape's bounds as the engine gives them (from its physics in Unity, from the
    shape as it holds it elsewhere) within 0.1 mm. An asset without collision must report none."""
    return _compare_collision(engine, receipt.get("collision"), bundle.sidecar.get("gameplay", {}).get("collision", []))


def _compare_collision(engine: str, got, want: list) -> tuple[list[str], dict]:
    frame = FRAMES[engine]
    if got is None:
        return (["collision: missing from the receipt"] if want else []), {}
    if not isinstance(got, list) or not all(isinstance(s, dict) for s in got):
        return [f"collision: {got!r} is not a list of shapes"], {}
    if not want:
        return ([f"collision: the engine reports {len(got)} shapes, the bundle has none"] if got else []), {}
    out: list[str] = []
    by_group: dict = {}
    for s in got:
        if s.get("group") in by_group:
            out.append(f"collision: {s.get('group')} reported twice")
        by_group[s.get("group")] = s
    extra = sorted(str(g) for g in set(by_group) - {w["group"] for w in want})
    if extra:
        out.append(f"collision: {extra} are not in the bundle")
    worst = 0.0
    kinds = []
    for w in want:
        e = by_group.get(w["group"])
        if e is None:
            out.append(f"collision: {w['group']} missing from the engine")
            continue
        if "name" in w and e.get("name") != w["name"]:
            out.append(f"collision: {w['name']} has native name {e.get('name')!r}")
        if e.get("node") != w.get("node"):
            out.append(f"collision: {w['group']} rides in {e.get('node')!r}, expected {w.get('node')!r}")
        if e.get("bone") != w.get("bone"):
            out.append(f"collision: {w['group']} rides on {e.get('bone')!r}, expected {w.get('bone')!r}")
        if e.get("shape") != w["shape"]:
            out.append(f"collision: {w['group']} is a {e.get('shape')}, expected a {w['shape']}")
            continue
        try:
            points = frame.to_program(np.asarray(e[ENGINE_POINTS[w["shape"]]], dtype=np.float64).reshape(-1, 3))
        except (KeyError, TypeError, ValueError):
            out.append(f"collision: {w['group']} has no {ENGINE_POINTS[w['shape']]}: {e!r}")
            worst = float("inf")
            continue
        d = _apart(points, shape_points(w))
        worst = max(worst, d)
        if not d <= TOLERANCE_M:
            out.append(f"collision: {w['group']}'s {ENGINE_POINTS[w['shape']]} off by {d * 1000:.2f} mm in the "
                       f"program frame")
        # Every shape gives its bounds as the engine has them: from its physics where it reports them (Unity).
        try:
            lo, hi = frame.bounds_to_program(e["bounds"]["min"], e["bounds"]["max"])
        except (KeyError, TypeError, ValueError):
            lo = hi = np.full(3, np.nan)
        want_points = shape_points(w)
        grow = w["radius"] if w["shape"] == "capsule" else 0.0
        off = float(max(np.abs(lo - (want_points.min(axis=0) - grow)).max(),
                        np.abs(hi - (want_points.max(axis=0) + grow)).max()))
        worst = max(worst, off) if off == off else float("inf")
        if "bounds" not in e:
            out.append(f"collision: {w['group']} gives no bounds")
        elif not off <= TOLERANCE_M:
            out.append(f"collision: {w['group']}'s bounds in the engine off by {off * 1000:.2f} mm")
        if w["shape"] == "capsule":
            r = e.get("radius")
            off = abs(float(r) / frame.scale - w["radius"]) if isinstance(r, (int, float)) else float("inf")
            worst = max(worst, off)
            if not off <= TOLERANCE_M:
                out.append(f"collision: {w['group']}'s radius off by {off * 1000:.2f} mm")
        kinds.append(e.get("type", w["shape"]))
    return out, {"shapes": len(want), "worst_mm": round(worst * 1000, 4), "types": sorted(set(map(str, kinds)))}


def _project_difference(expected, got, path="project"):
    """Locate one changed JSON field. Keep text payloads out of diagnostics."""
    if isinstance(expected, dict) and isinstance(got, dict):
        for key in sorted(expected.keys() | got.keys()):
            step = "." + key if re.fullmatch(r"[A-Za-z_]\w*", key) else "[" + json.dumps(key) + "]"
            field = path + step
            if key not in got:
                return f"{field} is missing"
            if key not in expected:
                return f"{field} is unexpected"
            if message := _project_difference(expected[key], got[key], field):
                return message
        return None
    if isinstance(expected, list) and isinstance(got, list):
        if len(got) != len(expected):
            return f"{path} has length {len(got)}, expected {len(expected)}"
        for i, (want, have) in enumerate(zip(expected, got)):
            if message := _project_difference(want, have, f"{path}[{i}]"):
                return message
        return None
    # A JSON number may be read back as a float. A boolean is a different JSON type.
    if type(expected) in (int, float) and type(got) in (int, float):
        if got != expected:
            return f"{path} is {got!r}, expected {expected!r}"
    elif type(expected) is not type(got):
        return f"{path} has type {type(got).__name__}, expected {type(expected).__name__}"
    elif expected != got:
        return f"{path} changed"
    return None


def compare_gameplay(engine: str, receipt: dict, bundle: Bundle) -> tuple[list[str], dict]:
    """The surface names and the mass as the engine keeps them, and each project namespace reported as skipped
    (carried, not read)."""
    side = bundle.sidecar.get("gameplay", {})
    got = receipt.get("gameplay")
    want_skipped = [f"project:{ns}" for ns in sorted(side.get("project", {}))]
    out: list[str] = []
    if got is None:
        if side.get("surface") or "mass_kg" in side:
            out.append("gameplay: missing from the receipt")
        got = {}
    if not isinstance(got, dict):
        return [f"gameplay: {got!r} is not a dict"], {}
    if (got.get("surface") or {}) != side.get("surface", {}):
        out.append(f"gameplay: surface {got.get('surface')!r}, expected {side.get('surface', {})!r}")
    if "mass_kg" in side:
        m = got.get("mass_kg")
        if not isinstance(m, (int, float)) or abs(m - side["mass_kg"]) > MASS_TOLERANCE * side["mass_kg"]:
            out.append(f"gameplay: mass_kg {m!r}, expected {side['mass_kg']!r}")
    elif got.get("mass_kg") is not None:
        out.append(f"gameplay: mass_kg {got.get('mass_kg')!r}, the bundle has none")
    observed = got.get("project")
    difference = _project_difference(side.get("project", {}), {} if observed is None else observed)
    if difference:
        out.append(f"gameplay: the project's own data differs from the bundle's at {difference[:400]}")
    skipped = receipt.get("skipped", [])
    missing = [s for s in want_skipped if s not in skipped]
    if missing:
        out.append(f"skipped: {missing} not reported")
    if not side:
        return out, {}
    checks = {"kept": got.get("kept", {}), "skipped": [s for s in skipped if isinstance(s, str)]}
    if states := side.get("damage"):
        names = [state["name"] for state in states]
        expected = [[names[0]], *[[name] for name in names], [names[0]]]
        if receipt.get("damage") != expected:
            out.append(f"damage: expected visible states {expected}, observed {receipt.get('damage')}")
        else:
            checks["damage"] = names
    return out, checks
