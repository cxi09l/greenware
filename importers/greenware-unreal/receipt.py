"""Run inside Unreal: import a bundle with greenware-unreal, read it back into a receipt, draw a picture.

    UnrealEditor-Cmd <project> -ExecutePythonScript=receipt.py -unattended -nosplash -RenderOffScreen
with GREENWARE_UNREAL_ARGS='{"bundle": ..., "out": ...}' in the environment.

UnrealEditor-Cmd exits when this script returns, so the work runs in one pass; anything that fails is
written to error.txt.
"""
import json
import math
import os
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]  # the package as a user installs it: it carries its own helpers

import unreal  # noqa: E402

from greenware_unreal import character, gameplay  # noqa: E402
from greenware_unreal.image import write_png  # noqa: E402
from greenware_unreal.importer import IMPORTER, follow, import_bundle, made_by_greenware, place_character, \
    swap_slot_meshes, damage_pieces, set_damage, animation_clips  # noqa: E402
from greenware_unreal.greenware_switch import VIEW  # noqa: E402

ARGS = json.loads(os.environ["GREENWARE_UNREAL_ARGS"])
OUT = Path(ARGS["out"])
WAIT_CAPTURES = int(ARGS.get("captures", 3))
SIZE = 512


def _pick(result, kind):
    """The values of one type from a Geometry Script tuple, in order."""
    items = result if isinstance(result, tuple) else (result,)
    return [x for x in items if isinstance(x, kind)]


def corners(sm, n_uv: int, lod: int = 0) -> dict:
    """A level's triangles as Unreal will draw them: read from the built render data, not the source
    model, so build settings (UV precision, normals) show in what is compared."""
    mesh = unreal.DynamicMesh()
    read = unreal.GeometryScriptMeshReadLOD()
    read.lod_type = unreal.GeometryScriptLODType.RENDER_DATA
    read.lod_index = lod
    options = unreal.GeometryScriptCopyMeshFromAssetOptions()
    unreal.GeometryScript_AssetUtils.copy_mesh_from_static_mesh_v2(sm, mesh, options, read)
    # Each triangle's material: the render data's material id is the slot its section draws with.
    return mesh_corners(mesh, [str(m.material_slot_name) for m in sm.static_materials], n_uv, lod, "render data")


def mesh_corners(mesh, slots: list, n_uv: int, lod: int, source: str, skeletal=None) -> dict:
    """A copied mesh's triangles, corner by corner, each triangle's material by its slot."""
    q = unreal.GeometryScript_MeshQueries
    ids = range(q.get_num_triangle_i_ds(mesh))  # a freshly copied mesh has no gaps in its triangle ids
    pos, nrm, uv, material = [], [], {str(s): [] for s in range(n_uv)}, []
    has_color = q.get_has_vertex_colors(mesh)
    sections = None
    if skeletal is not None and source == "render data":
        # The render copy carries raw section material IDs. Read the native per-level
        # material remap too, e.g. when the middle material disappeared at this distance.
        ed = unreal.get_editor_subsystem(unreal.SkeletalMeshEditorSubsystem)
        sections = [ed.get_lod_material_slot(skeletal, lod, i) for i in range(ed.get_num_sections(skeletal, lod))]
        layer = unreal.GeometryScriptGroupLayer()
    color = []
    for t in ids:
        if has_color:
            result = q.get_triangle_vertex_colors(mesh, t)
            if not all(_pick(result, bool)):
                raise RuntimeError(f"Unreal could not read vertex colours on triangle {t}")
            color.extend([v.r, v.g, v.b, v.a] for v in _pick(result, unreal.LinearColor))
        pos += [[v.x, v.y, v.z] for v in _pick(q.get_triangle_positions(mesh, t), unreal.Vector)]
        nrm += [[v.x, v.y, v.z] for v in _pick(q.get_triangle_normals(mesh, t), unreal.Vector)]
        for s in range(n_uv):
            uv[str(s)] += [[v.x, v.y] for v in _pick(q.get_triangle_u_vs(mesh, s, t), unreal.Vector2D)]
        if sections is not None:
            section, valid = unreal.GeometryScript_PolyGroups.get_triangle_polygroup_id(mesh, layer, t)
            if not valid or not 0 <= section < len(sections):
                raise ValueError(f"Could not read skeletal section at level {lod}, triangle {t}")
            index = sections[section]
        else:
            mid = [x for x in _pick(unreal.GeometryScript_Materials.get_triangle_material_id(mesh, t), int)
                   if not isinstance(x, bool)]  # the id, not the call's "is a triangle" flag
            index = mid[0] if mid else -1
        material.append(slots[index] if 0 <= index < len(slots) else "")
    return {"level": lod, "position": pos, "normal": nrm, "uv": uv, "material": material, "source": source,
            **({"color": color} if has_color else {})}


def two_sided(sm) -> list:
    """The material slots whose instance draws both faces."""
    return two_sided_slots(sm.static_materials)


def two_sided_slots(slots) -> list:
    names = set()
    for m in slots:
        mi = m.material_interface
        if isinstance(mi, unreal.MaterialInstance):
            o = mi.get_editor_property("base_property_overrides")
            if o.get_editor_property("override_two_sided") and o.get_editor_property("two_sided"):
                names.add(str(m.material_slot_name))
    return sorted(names)


MATERIAL_FIELDS = ("metallic", "roughness", "alpha_mode", "alpha_cutoff", "base_map", "mr_map", "base_color",
                   "normal_map", "normal_scale", "occlusion_map", "occlusion_strength")
ALPHA_MODES = {"BLEND_OPAQUE": "OPAQUE", "BLEND_MASKED": "MASK", "BLEND_TRANSLUCENT": "BLEND"}


def _effective(mi, flag: str, prop: str):
    """A base property as the instance draws with it: its own override where set, else its base material's."""
    o = mi.get_editor_property("base_property_overrides")
    if o.get_editor_property(flag):
        return o.get_editor_property(prop)
    return mi.get_base_material().get_editor_property(prop)


def _picture_size(t):
    """A texture's imported size, from the asset registry's Dimensions tag ("64x64"). In the headless editor
    Blueprint_GetSizeX was seen to give 32 x 32 for every texture, even a 1 x 1 and a 16 x 16 one (3 December
    2026; the cause was not established), so it is not used."""
    data = unreal.AssetRegistryHelpers.get_asset_registry().get_asset_by_object_path(t.get_path_name())
    try:
        w, h = str(data.get_tag_value("Dimensions")).split("x")
        return [int(w), int(h)]
    except (ValueError, AttributeError):
        return None


def _detail_inputs(base, terminal, normal):
    """Trace the actual texture and scalar connected to the generated graph."""
    mel = unreal.MaterialEditingLibrary

    def inputs(node, expected, count):
        if not isinstance(node, expected):
            raise ValueError(f"expected {expected.__name__} on the active material path")
        values = tuple(mel.get_inputs_for_material_expression(base, node))
        if len(values) != count:
            raise ValueError(f"unexpected wiring on {node.get_name()}")
        return values

    if normal:
        scaled, = inputs(terminal, unreal.MaterialExpressionNormalize, 1)
        sample, vector = inputs(scaled, unreal.MaterialExpressionMultiply, 2)
        pair, one = inputs(vector, unreal.MaterialExpressionAppendVector, 2)
        amount, second = inputs(pair, unreal.MaterialExpressionAppendVector, 2)
        if (amount != second or not isinstance(one, unreal.MaterialExpressionConstant)
                or one.get_editor_property("r") != 1.0):
            raise ValueError("cannot verify the XY normal scale")
        sampler = unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL
    else:
        start, sample, amount = inputs(terminal, unreal.MaterialExpressionLinearInterpolate, 3)
        if start or terminal.get_editor_property("const_a") != 1.0:
            raise ValueError("the occlusion blend no longer starts at white")
        pins = mel.get_input_node_output_names_for_material_expression(terminal)
        if len(pins) != 3 or pins[1] != "R":
            raise ValueError("cannot verify red-channel occlusion")
        sampler = unreal.MaterialSamplerType.SAMPLERTYPE_MASKS
    if (not isinstance(sample, unreal.MaterialExpressionTextureSampleParameter2D)
            or sample.get_editor_property("sampler_type") != sampler
            or not isinstance(amount, unreal.MaterialExpressionScalarParameter)):
        raise ValueError("unexpected texture or scalar on the active material path")
    return str(sample.get_editor_property("parameter_name")), str(amount.get_editor_property("parameter_name"))


def _surface_settings(mi, base, textures, scalars, out, skipped):
    """Read the active parent connections, instance controls and imported linear images."""
    mel = unreal.MaterialEditingLibrary
    for field, name, factor, prop in (("normal", "Normal", "Scale", unreal.MaterialProperty.MP_NORMAL),
                                      ("occlusion", "Occlusion", "Strength", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)):
        image, control = name + "Map", name + factor
        map_key, amount_key = field + "_map", field + "_" + factor.lower()
        if image not in textures and control not in scalars:
            continue
        if image not in textures or control not in scalars or not base:
            skipped[map_key] = skipped[amount_key] = f"cannot locate both {image} and {control}"
            continue
        terminal = mel.get_material_property_input_node(base, prop)
        try:
            if _detail_inputs(base, terminal, field == "normal") != (image, control):
                raise ValueError(f"{image} or {control} has been replaced")
        except (ValueError, AttributeError) as error:
            skipped[map_key] = skipped[amount_key] = str(error)
            continue
        out[amount_key] = float(mel.get_material_instance_scalar_parameter_value(mi, control))
        texture = mel.get_material_instance_texture_parameter_value(mi, image)
        default = mel.get_material_default_texture_parameter_value(base, image)
        bound = bool(terminal and texture and texture != default and not texture.get_editor_property("srgb"))
        out[map_key] = bound
        if bound:
            size = _picture_size(texture)
            if size:
                out[map_key + "_size"] = size
            else:
                skipped[map_key + "_size"] = f"Unreal did not report the {image} dimensions"
            out[map_key + "_input"] = type(terminal).__name__
            if field == "normal":
                out["normal_flip_green"] = bool(texture.get_editor_property("flip_green_channel"))


def material_settings(mi) -> dict:
    """A slot's material settings as its Unreal material instance holds them (M1-04): the instance's own
    parameter values, its blend mode and cut-off, and the pictures its parameters sample."""
    mel = unreal.MaterialEditingLibrary
    if not isinstance(mi, unreal.MaterialInstance):
        why = f"the slot holds a {type(mi).__name__}, not a material instance" if mi else "no material is bound"
        return {"not_read": {f: why for f in MATERIAL_FIELDS}}
    out, skipped = {}, {}
    base = mi.get_base_material()
    out["parent"] = base.get_name() if base else ""
    scalars = {str(n) for n in mel.get_scalar_parameter_names(mi)}
    if "GlowStrength" in scalars and "Glow" in {str(n) for n in mel.get_vector_parameter_names(mi)}:
        c = mel.get_material_instance_vector_parameter_value(mi, "Glow")
        out["glow"] = [c.r, c.g, c.b]
        out["glow_strength"] = float(mel.get_material_instance_scalar_parameter_value(mi, "GlowStrength"))
    for field, name in (("metallic", "Metallic"), ("roughness", "Roughness")):
        if name in scalars:  # the instance's value, or its parent's default where it sets none
            out[field] = float(mel.get_material_instance_scalar_parameter_value(mi, name))
        else:
            skipped[field] = f"{out['parent']} has no {name} parameter"
    if "BaseColor" in {str(n) for n in mel.get_vector_parameter_names(mi)}:
        c = mel.get_material_instance_vector_parameter_value(mi, "BaseColor")  # a linear colour
        out["base_color"] = [c.r, c.g, c.b, c.a]
    else:
        skipped["base_color"] = f"{out['parent']} has no BaseColor parameter"
    textures = {str(n) for n in mel.get_texture_parameter_names(mi)}
    _surface_settings(mi, base, textures, scalars, out, skipped)
    for field, name in (("base_map", "BaseMap"), ("mr_map", "MRMap")):
        bound = False
        if name in textures:
            # The textured parent always samples a picture: its default, a 1x1 white stand-in, means none.
            t = mel.get_material_instance_texture_parameter_value(mi, name)
            stand_in = mel.get_material_default_texture_parameter_value(base, name) if base else None
            bound = t is not None and t != stand_in and not t.get_name().startswith("T_GreenwareWhite")
            size = _picture_size(t) if bound else None
            if size:
                out[f"{field}_size"] = size
        out[field] = bound  # a parent with no such parameter samples no picture
    mode = _effective(mi, "override_blend_mode", "blend_mode")
    out["blend_mode"] = str(mode.name) if hasattr(mode, "name") else str(mode)
    out["alpha_mode"] = ALPHA_MODES.get(out["blend_mode"], out["blend_mode"])
    if out["alpha_mode"] == "MASK":
        out["alpha_cutoff"] = float(_effective(mi, "override_opacity_mask_clip_value", "opacity_mask_clip_value"))
    if skipped:
        out["not_read"] = skipped
    return out


def materials_of(slots, drawn) -> dict:
    """Each slot's material settings, by slot name (the role), for the slots the levels' triangles draw with: a
    reused mesh can keep slots from an earlier import of the same asset that nothing draws."""
    out = {}
    for m in slots:
        name = str(m.material_slot_name)
        if name in drawn and name not in out:
            try:
                out[name] = material_settings(m.get_editor_property("material_interface"))
            except Exception as e:  # say why in the receipt rather than lose the whole receipt
                out[name] = {"not_read": {f: f"Unreal could not read it: {type(e).__name__}: {e}"
                                          for f in MATERIAL_FIELDS}}
    return out


def bound_of(slots, drawn) -> dict:
    """The material each drawn slot holds, by its path, and whether the project made it or Greenware did (M1-12)."""
    out = {}
    for m in slots:
        name, mi = str(m.material_slot_name), m.get_editor_property("material_interface")
        if name in drawn:
            made = "none" if mi is None else "greenware" if made_by_greenware(mi) else "project"
            entry = {"id": mi.get_path_name() if mi else None, "from": made}
            if entry not in out.setdefault(name, []):
                out[name].append(entry)
    return out


def role_list() -> dict:
    """The project's own role instances, by role name: each untagged MI_<name> under /Game/Greenware/Roles (M1-12)."""
    library, folder = unreal.EditorAssetLibrary, "/Game/Greenware/Roles"
    if not library.does_directory_exist(folder):
        return {}
    out = {}
    for path in library.list_assets(folder, recursive=False):
        mi = library.load_asset(path)
        if isinstance(mi, unreal.MaterialInterface) and mi.get_name().startswith("MI_") and not made_by_greenware(mi):
            out[mi.get_name()[3:]] = mi.get_path_name()
    return out


def world_corners(comps, lod: int = 0) -> dict:
    """A level's corners over several components, each moved to its place in the world by Unreal."""
    out = {"level": lod, "position": [], "normal": [], "uv": {}, "material": [], "source": "render data"}
    sets = None
    for comp in comps:
        sm = comp.static_mesh
        subsystem = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
        local = corners(sm, subsystem.get_num_uv_channels(sm, lod), lod)
        xf = comp.get_world_transform()
        white = [1., 1., 1., 1.]
        if "color" in local:
            if "color" not in out:
                out["color"] = [white] * len(out["position"])
            out["color"].extend(local["color"])
        elif "color" in out:
            out["color"].extend([white] * len(local["position"]))
        out["material"] += local["material"]
        out["position"] += [_vec(unreal.MathLibrary.transform_location(xf, unreal.Vector(*p))) for p in local["position"]]
        out["normal"] += [_vec(unreal.MathLibrary.transform_direction(xf, unreal.Vector(*n))) for n in local["normal"]]
        sets = set(local["uv"]) if sets is None else sets & set(local["uv"])
        for s, values in local["uv"].items():
            out["uv"].setdefault(s, []).extend(values)
    out["uv"] = {s: v for s, v in out["uv"].items() if s in (sets or set())}
    return out


def _list(result):
    """Geometry Script returns (mesh, values, ...): the first part that is a list."""
    if not isinstance(result, tuple):
        return result
    return next(x for x in result if isinstance(x, (list, unreal.Array)))


def _skeletal(skm, lod_type=None, level=0):
    """The requested skeletal mesh level as a DynamicMesh, with its bone weights: from its source model, or from the
    built render data when asked and Unreal can."""
    mesh = unreal.DynamicMesh()
    read = unreal.GeometryScriptMeshReadLOD()
    read.lod_index = level
    if lod_type is not None:
        read.lod_type = lod_type
    unreal.GeometryScript_AssetUtils.copy_mesh_from_skeletal_mesh(
        skm, mesh, unreal.GeometryScriptCopyMeshFromAssetOptions(), read)
    return mesh


def _drawn(skm, level=0):
    """The skeletal mesh as Unreal will draw it, if Geometry Script reads its render data; else its source model."""
    try:
        mesh = _skeletal(skm, unreal.GeometryScriptLODType.RENDER_DATA, level)
        if unreal.GeometryScript_MeshQueries.get_num_triangle_i_ds(mesh) > 0:
            return mesh, "render data"
    except Exception:  # noqa: BLE001 (Unreal raises its own types for an unsupported read)
        pass
    return _skeletal(skm, level=level), "source model"


def _clip(skm):
    """The AnimSequence beside the skeletal mesh on its skeleton: the test clip Interchange made."""
    recorded = animation_clips(skm)
    if recorded:
        return recorded["test"]
    folder = skm.get_path_name().rsplit("/", 1)[0]
    skeleton = skm.get_editor_property("skeleton")
    for path in unreal.EditorAssetLibrary.list_assets(folder, recursive=False):
        asset = unreal.EditorAssetLibrary.load_asset(path)
        if isinstance(asset, unreal.AnimSequence) and asset.get_editor_property("skeleton") == skeleton:
            return asset
    raise ValueError(f"no clip on {skm.get_name()}'s skeleton in {folder}")


def _character_collision(skm):
    physics = skm.get_editor_property("physics_asset")
    if not physics or not unreal.EditorAssetLibrary.get_metadata_tag(physics, character.PHYSICS_TAG):
        return []
    rows = []
    active = unreal.get_default_object(unreal.PhysicsAssetToolset).call_method("GetBodyNames", args=(physics,))
    for bone, body in character._body_setups(physics).items():
        if bone not in active:
            continue
        holder = unreal.StaticMesh()
        setup = unreal.BodySetup(outer=holder)
        holder.set_editor_property("body_setup", setup)
        setup.set_editor_property("agg_geom", body.get_editor_property("agg_geom"))
        for shape in gameplay.read_back(holder)["collision"]:
            rows.append({**shape, "bone": bone})
    return rows


def _placed_shapes(shapes, frames, owner="bone"):
    rows = []
    for shape in shapes:
        key = {"box": "corners", "hull": "points", "capsule": "ends"}[shape["shape"]]
        points = [_vec(frames[shape.get(owner)].transform_location(unreal.Vector(*p))) for p in shape[key]]
        radius = shape.get("radius", 0.0)
        bounds = {"min": [min(p[i] for p in points) - radius for i in range(3)],
                  "max": [max(p[i] for p in points) + radius for i in range(3)]}
        rows.append({**shape, key: points, "bounds": bounds})
    return rows


def _played_sockets(mesh, component):
    names = json.loads(unreal.EditorAssetLibrary.get_metadata_tag(mesh, character.SOCKETS_TAG) or "[]")
    if not names:
        return []
    out = []
    space = unreal.RelativeTransformSpace.RTS_COMPONENT
    for name in names:
        sock = mesh.find_socket(name)
        if not sock or not component.does_socket_exist(name):
            continue
        xf = component.get_socket_transform(name, space)
        q = xf.rotation
        out.append({"name": str(sock.get_editor_property("socket_name")), "type": sock.get_class().get_name(),
                    "parent": str(sock.get_editor_property("bone_name")), "position": _vec(xf.translation),
                    "axes": [_vec(q.get_axis_x()), _vec(q.get_axis_y()), _vec(q.get_axis_z())]})
    return out


def skin_receipt(skm, mesh, component, sidecar: dict, swaps: dict | None = None, level=0) -> tuple:
    """Read the placed component's evaluated vertices at every sampled time in its native clip; with swap slots
    (M1-51), each slot's component after the asset's own, by name, each playing the same clip."""
    swaps = swaps or {}
    components = [component] + [swaps[name][1] for name in sorted(swaps)]
    pose_lib, world = unreal.AnimPoseExtensions, unreal.AnimPoseSpaces.WORLD
    weights_lib = unreal.GeometryScript_BoneWeights
    clip = _clip(skm)
    info = list(_list(weights_lib.get_all_bones_info(mesh)))
    names = [str(b.name) for b in info]
    parents = [int(b.parent_index) for b in info]
    skeleton = skm.get_editor_property("skeleton")
    rest_pose = pose_lib.get_reference_pose(skeleton)
    rest = {n: pose_lib.get_ref_bone_pose(rest_pose, n, world) for n in names}
    bones = [{"name": n, "parent": names[p] if p >= 0 else skm.get_name(), "head": _vec(rest[n].translation)}
             for n, p in zip(names, parents)]
    shapes = _character_collision(skm)
    component.play_animation(clip, False)  # the body plays; each slot follows its pose (place_character)
    component.stop()

    ranges = []
    slot_names = {obj: name for name, (_, obj) in swaps.items()}

    def read_vertices(at, record=False):
        out = []
        pose(component, components[1:], at)
        for c in components:
            points = (unreal.GreenwareSkinProbeLibrary.read_skin_level(c, level) if level
                      else unreal.GreenwareSkinProbeLibrary.read_skin_vertices(c))
            if not points:
                raise RuntimeError("The Unreal skin probe returned no evaluated vertices from the placed mesh")
            if record:
                ranges.append({"slot": slot_names.get(c), "count": len(points)})
            out += [_vec(p) for p in points]
        return out

    rest_vertices = read_vertices(0.0, record=True)
    sockets = _played_sockets(skm, component)
    poses = []
    for at in sidecar["skeleton"]["clip"]["samples_s"]:
        points = read_vertices(at)
        posed = {n: component.get_socket_transform(n, unreal.RelativeTransformSpace.RTS_COMPONENT) for n in names}
        entry = {"at": at, "position": points, "bones": {n: _vec(posed[n].translation) for n in names}}
        if sockets:
            entry["sockets"] = _played_sockets(skm, component)
        if shapes:
            entry["collision"] = _placed_shapes(shapes, posed)
        poses.append(entry)
    read_vertices(0.0)  # Restore the placed component to its bind pose before the picture.
    settings = clip.get_editor_property("bone_compression_settings")
    codecs = [c.get_class().get_name() for c in settings.get_editor_property("codecs")]
    skin = {"skinned_by": "engine", "vertex_reader": "USkinnedMeshComponent::GetCPUSkinnedVertices",
            "clip": {"name": clip.get_name(), "length_s": clip.get_play_length(), "codecs": codecs},
            "bones": bones, "rest": {"position": rest_vertices}, "poses": poses,
            "skeleton": skeleton.get_path_name()}
    if swaps:
        skin["vertex_ranges"] = ranges
        if level == 0:
            skin["slots"] = [_swap_slot(name, *swaps[name], components) for name in sorted(swaps)]
    return skin, sockets, _placed_shapes(shapes, rest)


def pose(body, followers, at) -> None:
    """The body's clip at `at`, and each swap slot's component made to take that pose now (M1-51)."""
    body.set_position(float(at), False)
    for f in followers:
        follow(f, body)


def redraw(components) -> None:
    """Make each shown component draw the pose it holds: out of play, a pose set without a tick is not yet drawn, and
    reading the skin through the probe builds the component's render state again from its bones."""
    for c in components:
        if c.is_visible():
            unreal.GreenwareSkinProbeLibrary.read_skin_vertices(c)


def _swap_slot(name, mesh, comp, components) -> dict:
    """A swap slot as Unreal holds it (M1-51): its own SkeletalMesh and placed component, the Skeleton it is on, its
    bones in its mesh's order and its triangles; and whether set_visibility(False) hides it alone, and True shows
    again what was shown."""
    def shown():
        return [c.is_visible() for c in components]

    before = shown()
    comp.set_visibility(False, True)
    hidden = shown()
    comp.set_visibility(True, True)
    after = shown()
    i = components.index(comp)
    info = list(_list(unreal.GeometryScript_BoneWeights.get_all_bones_info(_skeletal(mesh))))
    drawn, _ = _drawn(mesh)
    return {"name": name, "object": mesh.get_name(), "skeleton": mesh.get_editor_property("skeleton").get_path_name(),
            "joints": [str(b.name) for b in info],
            "triangles": unreal.GeometryScript_MeshQueries.get_num_triangle_i_ds(drawn),
            "hides": not hidden[i] and all(h == b for k, (h, b) in enumerate(zip(hidden, before)) if k != i),
            "shows": after == before and before[i]}


def _joined(corners: list) -> dict:
    """Several meshes' corners as one level's."""
    out = {**corners[0]}
    for c in corners[1:]:
        for key in ("position", "normal", "material"):
            out[key] = out[key] + c[key]
        out["uv"] = {s: out["uv"][s] + c["uv"].get(s, []) for s in out["uv"]}
        if "color" in out or "color" in c:
            out["color"] = (out.get("color") or [[1.0, 1.0, 1.0, 1.0]] * (len(out["position"]) - len(c["position"]))) \
                + (c.get("color") or [[1.0, 1.0, 1.0, 1.0]] * len(c["position"]))
    return out


def read_back_skinned(skm, component, sidecar: dict, swaps: dict | None = None) -> dict:
    """A skinned asset's receipt: its level 0 as Unreal draws it (render data when Geometry Script reads it), each
    slot's bound material and the UV precision it is built with, and the placed component's evaluated skin."""
    drawn, source = _drawn(skm)
    mesh = _skeletal(skm)
    slots = skm.get_editor_property("materials")
    try:
        n_uv = unreal.GeometryScript_MeshUVFunctions.get_num_uv_sets(drawn)
    except AttributeError:
        n_uv = 1 + max(int(v["set"]) for v in sidecar["values"].values())
    level0 = mesh_corners(drawn, [str(m.material_slot_name) for m in slots], n_uv, 0, source)
    every = list(slots) + [m for n in sorted(swaps or {}) for m in swaps[n][0].get_editor_property("materials")]
    if swaps:  # each swap slot's own mesh (M1-51), by name, after the asset's
        level0 = _joined([level0] + [mesh_corners(_drawn(swaps[n][0])[0], [str(m.material_slot_name) for m in
                                                  swaps[n][0].get_editor_property("materials")], n_uv, 0, source)
                                     for n in sorted(swaps)])
    bound = {}
    for m in every:
        mi = m.get_editor_property("material_interface")
        bound[str(m.material_slot_name)] = mi.get_path_name() if mi else None
    build = unreal.get_editor_subsystem(unreal.SkeletalMeshEditorSubsystem).get_lod_build_settings(skm, 0)
    pts = level0["position"]
    lo = [min(p[i] for p in pts) for i in range(3)]
    hi = [max(p[i] for p in pts) for i in range(3)]
    mats = sorted(set(level0["material"]))
    entry = {"level": 0, "triangles": len(pts) // 3, "materials": mats}
    skin, sockets, shapes = skin_receipt(skm, mesh, component, sidecar, swaps)
    levels = [entry]
    switch = {}
    if len(sidecar["levels"]) > 1:
        sizes = list(unreal.GreenwareSkinProbeLibrary.read_skin_switch(skm))
        switch = {"switch": {"view": VIEW, "unit": "screen_size", "values": sizes[1:],
                             "sphere_radius_cm": skm.get_bounds().sphere_radius, "slots": {}}}
        for name, (garment, _) in (swaps or {}).items():
            switch["switch"]["slots"][name] = {
                "values": list(unreal.GreenwareSkinProbeLibrary.read_skin_switch(garment))[1:],
                "sphere_radius_cm": garment.get_bounds().sphere_radius,
            }
        skin["far"] = []
        for k in range(1, len(sizes)):
            pieces = []
            for body in [skm, *[swaps[n][0] for n in sorted(swaps or {})]]:
                surface, what = _drawn(body, k)
                roles = [str(m.material_slot_name) for m in body.get_editor_property("materials")]
                pieces.append(mesh_corners(surface, roles, n_uv, k, what, body))
            data = _joined(pieces) if swaps else pieces[0]
            data["level"] = k
            levels.append({"level": k, "triangles": len(data["position"]) // 3,
                           "materials": sorted(set(data["material"])), "corners": data})
            posed, _, _ = skin_receipt(skm, mesh, component, sidecar, swaps, k)
            skin["far"].append({"level": k, **posed})
    return {
        "receipt": "receipt-1", "engine": "unreal",
        "engine_version": unreal.SystemLibrary.get_engine_version(), "importer": IMPORTER,
        "asset": skm.get_name(), "levels": levels, **switch,
        "objects": [{"name": skm.get_name(), "type": "skeletal mesh", **entry, "uv_channels": n_uv, "bound": bound,
                     "full_precision_uvs": build.get_editor_property("use_full_precision_u_vs")}],
        "bounds": {"min": lo, "max": hi}, "corners": level0, "two_sided": two_sided_slots(every),
        "materials": materials_of(every, mats), "bound": bound_of(every, mats), "role_list": role_list(), "collision": shapes,
        "gameplay": {"kept": {"collision": "native"} if shapes else {}}, "sockets": sockets,
        "picture": "", "renderer": "", "skipped": [], "skin": skin,
        "names": names_of(skm.get_name(), [], every, sockets, shapes, set(mats)),
    }


def write_rgba_png(path: Path, pixels, alpha, width: int, height: int) -> None:
    """An 8-bit RGBA PNG from Unreal's colours and a separate alpha (M2-08)."""
    import struct
    import zlib

    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for c, a in zip(pixels[y * width:(y + 1) * width], alpha[y * width:(y + 1) * width]):
            rows += bytes((c.r, c.g, c.b, a))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))


def names_of(root: str, nodes: list, slots, sockets: list, shapes: list, drawn) -> dict:
    """The names Unreal holds after the import (M2-08): the mesh's own name (or, with moving parts, each component's
    and the component it is attached to), each material slot's own name, each socket with the mesh or bone it is on,
    and each collision shape's own name in its body (without Greenware's prefix) or its component's tag, with the
    component or bone it rides on. `drawn`: the slots some section of some far level draws with, from the render
    data. A slot the importer kept from an earlier revision of the asset, which nothing draws now, is listed apart in
    `unused_slots` (the importer keeps slot indices across revisions on purpose, f46086e0)."""
    out_slots, unused = [], []
    for m in slots:
        name = str(m.material_slot_name)
        into = out_slots if name in drawn else unused
        if name not in into:
            into.append(name)
    return {"nodes": [{"name": root, "parent": None}, *nodes],
            "slots": out_slots, "unused_slots": unused,
            "attachments": [{"name": s["name"], "parent": s["parent"]} for s in sockets],
            "colliders": [{"name": c.get("name"), "parent": c.get("attached_to", c.get("bone") or c.get("node") or root)}
                          for c in shapes]}


def _vec(v) -> list:
    return [v.x, v.y, v.z]


def _joint(comp) -> dict | None:
    """The joint the importer stored in a component's tags, or None."""
    tags = dict(str(t).split(":", 1) for t in comp.component_tags if ":" in str(t))
    if "greenware_joint" not in tags:
        return None
    return {"kind": tags["greenware_joint"], "axis": [float(c) for c in tags["greenware_axis"].split(",")],
            "limits": [float(c) for c in tags["greenware_limits"].split(",")]}


def _moved(comp, rest, joint: dict, at: float) -> None:
    """Move a component `at` (metres or degrees) from its rest, in its own frame, as Unreal composes it."""
    axis = unreal.Vector(*joint["axis"])
    if joint["kind"] == "slide":
        delta = unreal.Transform(location=axis * (100.0 * at))
    else:
        delta = unreal.Transform(rotation=unreal.MathLibrary.rotator_from_axis_and_angle(axis, at))
    comp.set_relative_transform(unreal.MathLibrary.compose_transforms(delta, rest), False, True)


def sockets_of(comps) -> list:
    """Greenware's sockets on each component's mesh: the mesh it rides on (named after its node), its place and
    its own axes, in the world, as Unreal places them."""
    out = []
    for comp in comps:
        for s in comp.static_mesh.get_sockets_by_tag("greenware"):
            xf = comp.get_socket_transform(s.socket_name, unreal.RelativeTransformSpace.RTS_WORLD)
            q = xf.rotation
            out.append({"name": str(s.socket_name), "type": s.get_class().get_name(),
                        "parent": comp.static_mesh.get_name(), "position": _vec(xf.translation),
                        "axes": [_vec(q.get_axis_x()), _vec(q.get_axis_y()), _vec(q.get_axis_z())]})
    return sorted(out, key=lambda s: s["name"])


def _subtree(comp, comps) -> list:
    """A component and the static mesh components attached under it."""
    out = [comp]
    for c in comps:
        p = c.get_attach_parent()
        while p is not None:
            if p == comp:
                out.append(c)
                break
            p = p.get_attach_parent()
    return [c for c in out if isinstance(c, unreal.StaticMeshComponent)]


def assembly_switch(comps, count, subsystem):
    """Read the native screen thresholds and component culling as distances at the reference view."""
    if count == 1:
        return {}
    handovers = [[] for _ in range(count - 1)]
    settings = {}
    half_fov = math.tan(math.radians(VIEW["fov_deg"] / 2))
    scale = unreal.SystemLibrary.get_console_variable_float_value("r.StaticMeshLODDistanceScale")
    for comp in comps:
        mesh = comp.static_mesh
        sizes = list(subsystem.get_lod_screen_sizes(mesh))[1:]
        sphere_m = mesh.get_bounds().sphere_radius / 100.0
        cutoff_m = comp.get_editor_property("ld_max_draw_distance") / 100.0
        distances = [sphere_m / (size * half_fov) for size in sizes]
        settings[comp.get_name()] = {"screen_sizes": sizes, "sphere_radius_m": sphere_m, "cutoff_m": cutoff_m}
        if cutoff_m:
            distances.append(cutoff_m)
        elif mesh.get_num_lods() < count:
            raise ValueError(f"{comp.get_name()} remains visible after its last mesh level")
        for i, distance in enumerate(distances):
            handovers[i].append(distance)
    for values in handovers:
        if not values or not all(math.isclose(v, values[0], rel_tol=1e-5) for v in values):
            raise ValueError(f"assembly components disagree on their native hand-over distances: {values}")
    return {"switch": {"view": VIEW, "unit": "distance_m", "values": [values[0] for values in handovers],
                       "distance_scale": scale, "components": settings}}


def _root_proxy_collision(actor) -> list:
    rows = []
    for component in actor.get_components_by_class(unreal.ShapeComponent):
        name = next((str(tag).removeprefix(gameplay.COMPONENT_TAG) for tag in component.component_tags
                     if str(tag).startswith(gameplay.COMPONENT_TAG)), None)
        if name is None:
            continue
        if isinstance(component, unreal.BoxComponent):
            half = component.get_unscaled_box_extent()
            points = [[sx * half.x, sy * half.y, sz * half.z]
                      for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
            row = {"shape": "box", "corners": points}
        else:
            radius = component.get_unscaled_capsule_radius()
            half = component.get_unscaled_capsule_half_height() - radius
            row = {"shape": "capsule", "ends": [[0, 0, -half], [0, 0, half]], "radius": radius}
        parent = component.get_attach_parent()
        row.update(group=name, name=name, type=type(component).__name__,
                   attached_to=parent.get_name() if parent is not None else None)
        rows.extend(_placed_shapes([row], {None: component.get_world_transform()}))
    return rows


def _assembly_collision(components) -> list:
    rows = []
    for component in components:
        name = component.get_name()
        if _joint(component) is None:
            continue
        native = gameplay.read_back(component.static_mesh)["collision"]
        tagged = [{**entry, "node": name} for entry in native]
        rows.extend(_placed_shapes(tagged, {name: component.get_world_transform()}, owner="node"))
    return rows


def _damage(actor, states):
    if not states:
        return []

    def shown():
        pieces = damage_pieces(actor)
        if any(comp.is_visible() == comp.get_editor_property("hidden_in_game") for comp in pieces.values()):
            raise ValueError("Damage visibility differs between the editor and the game")
        return [name for name, comp in pieces.items() if comp.is_visible()]

    history = [shown()]
    for state in [*states, states[0]]:
        set_damage(actor, state["name"])
        history.append(shown())
    return history


def _frame_name(actor, root, meshes):
    """A meshless frame is a SceneComponent between Unreal's default root and the moving meshes."""
    if root is not None:
        return root.get_name()
    for component in meshes:
        parent = component.get_attach_parent()
        if parent is not None and parent not in meshes:
            return parent.get_name()
    return actor.root_component.get_name()


def read_back_assembly(actor, sidecar: dict) -> dict:
    """An asset with moving parts, placed from its Blueprint: every component's mesh in its world place, and
    each joint moved by Unreal to each limit from its tags."""
    subsystem = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    comps = sorted(actor.get_components_by_class(unreal.StaticMeshComponent), key=lambda c: c.get_name())
    levels, objects = [], []
    for lod in range(len(sidecar["levels"])):
        triangles, materials = 0, []
        visible = [c for c in comps if c.static_mesh.get_num_lods() > lod]
        for comp in visible:
            sm = comp.static_mesh
            # the materials this level's triangles draw with, from its render data (no slot-list fallback, which
            # kept a material a far level had dropped)
            mats = sorted(set(corners(sm, subsystem.get_num_uv_channels(sm, lod), lod)["material"]))
            triangles += sm.get_num_triangles(lod)
            materials += [m for m in mats if m not in materials]
            objects.append({"name": comp.get_name() if lod == 0 else f"{comp.get_name()}_L{lod}",
                            "type": "static mesh component lod", "level": lod,
                            "triangles": sm.get_num_triangles(lod), "materials": mats,
                            "full_precision_uvs": subsystem.get_lod_build_settings(sm, lod).use_full_precision_u_vs,
                            "uv_channels": subsystem.get_num_uv_channels(sm, lod)})
        entry = {"level": lod, "triangles": triangles, "materials": materials}
        if lod > 0:  # level 0's corners are the receipt's own `corners`
            entry["corners"] = world_corners(visible, lod)
        levels.append(entry)
    level0 = world_corners(comps)
    pos = level0["position"]
    joints = []
    for comp in comps:
        joint = _joint(comp)
        if joint is None:
            continue
        rest = comp.get_relative_transform()
        moved = []
        for at in joint["limits"]:
            _moved(comp, rest, joint, at)
            inside = _subtree(comp, comps)
            moved.append({"at": at, "corners": world_corners(inside), "sockets": sockets_of(comps),
                          "collision": _assembly_collision(inside)})
        comp.set_relative_transform(rest, False, True)
        joints.append({"node": comp.get_name(), "parent": comp.get_attach_parent().get_name(), "kind": joint["kind"],
                       "limits": joint["limits"], "pivot": _vec(comp.get_world_location()), "moved": moved})
    root = next((c for c in comps if c.get_name() == sidecar["asset"]), None)
    owner = root
    if root is None and sidecar.get("gameplay", {}).get("damage"):
        pieces = damage_pieces(actor)
        owner = pieces[min(pieces)]
        # The gameplay data needs a mesh. The assembly and its colliders still
        # belong to the scene component that carries the state alternatives.
        root = owner.get_attach_parent()
    played = gameplay.read_back(owner.static_mesh) if owner is not None else {"collision": [], "gameplay": {"kept": {}}}
    attached = _assembly_collision(comps) + _root_proxy_collision(actor)
    if attached:
        played["collision"].extend(attached)
        played["gameplay"]["kept"]["collision"] = "native"
    return {
        "receipt": "receipt-1", "engine": "unreal",
        "engine_version": unreal.SystemLibrary.get_engine_version(), "importer": IMPORTER,
        "asset": sidecar["asset"], "levels": levels, "objects": objects,
        "bounds": {"min": [min(p[i] for p in pos) for i in range(3)], "max": [max(p[i] for p in pos) for i in range(3)]},
        "nanite": any(subsystem.get_nanite_settings(c.static_mesh).enabled for c in comps),
        "corners": level0, "two_sided": sorted({m for c in comps for m in two_sided(c.static_mesh)}),
        "materials": materials_of([s for c in comps for s in c.static_mesh.static_materials],
                                  {m for lv in levels for m in lv["materials"]}),
        "bound": bound_of([s for c in comps for s in c.static_mesh.static_materials],
                          {m for lv in levels for m in lv["materials"]}), "role_list": role_list(),
        "joints": joints, "sockets": sockets_of(comps), "picture": "", "renderer": "",
        "names": names_of(_frame_name(actor, root, comps),
                          [{"name": j["node"], "parent": j["parent"]} for j in joints],
                          [s for c in comps for s in c.static_mesh.static_materials], sockets_of(comps),
                          played["collision"], {m for lv in levels for m in lv["materials"]}),
        "collision": played["collision"], "gameplay": played["gameplay"],
        "damage": _damage(actor, sidecar.get("gameplay", {}).get("damage", [])),
        "skipped": [f"project:{ns}" for ns in sorted(played["gameplay"].get("project", {}))],
        **assembly_switch(comps, len(levels), subsystem),
    }


# A measured calibration of Unreal's light units for this capture (a proposal): a matte surface's return per unit of
# directional light intensity, under the sheet views' fixed exposure, measured on the test box. Re-measure if the
# exposure changes.
UNREAL_RETURN = 0.39


def _neutral(pixel):
    """Use the review sheet's display curve on each linear sample, including bright emitters."""
    rgb = [max(0., v) for v in (pixel.r, pixel.g, pixel.b)]
    low = min(rgb)
    lift = low - 6.25 * low * low if low < .08 else .04
    rgb = [v - lift for v in rgb]
    high = max(rgb)
    if high > .76:
        shoulder = 1. - .0576 / (high - .52)
        weight = 1. / (1. + .15 * (high - shoulder))
        rgb = [shoulder * (1. + weight * (v / high - 1.)) for v in rgb]
    return rgb


def _display(rgb):
    r, g, b = [round(255. * (12.92 * v if v < .0031308 else 1.055 * v ** (1. / 2.4) - .055)) for v in rgb]
    return unreal.Color(r=r, g=g, b=b, a=255)  # FColor's positional order is BGRA


def _resolve(pixels, size):
    """Resolve four native orthographic samples in linear display space. A half-covered pixel is 127."""
    width = size * 2
    if len(pixels) != width * width:
        raise ValueError("Unreal did not return the requested four samples per pixel")
    rgb, alpha = [], []
    for y in range(0, width * width, 2 * width):
        for k in range(y, y + width, 2):
            taps = pixels[k], pixels[k + 1], pixels[k + width], pixels[k + width + 1]
            rgb.append(_display([sum(channel) / 4 for channel in zip(*map(_neutral, taps))]))
            coverage = 1. - sum(p.a for p in taps) / 4
            alpha.append(max(0, min(255, math.ceil(coverage * 255. - .5))))
    return rgb, alpha


def sky_reflections(actors, light, light_return):
    """Integrate equal areas of the review sky into Unreal's specular term only."""
    import base64

    sky = light["environment"]
    rgba = base64.b64decode(sky["linear_rgba"], validate=True)
    width, height = sky["width"], sky["height"]
    if width <= 0 or height <= 0 or len(rgba) != 4 * width * height:
        raise ValueError("Incomplete look-1 sky")
    count = 40
    # Each disk covers 4 pi / count steradians. Use a golden-angle spiral
    # so there is no seam of bright samples over the principal views.
    diameter = math.degrees(2 * math.acos(1. - 2. / count))
    used = 0
    for i in range(count):
        z = 1. - (2 * i + 1.) / count
        r = math.sqrt(1. - z * z)
        angle = i * math.pi * (3. - math.sqrt(5.))
        # In the sheet frame y is up. Unreal maps (x, y, z) to (x, z, y).
        x, y = r * math.cos(angle), r * math.sin(angle)
        u = int((angle / (2. * math.pi) + .5) * width) % width
        v = int(math.acos(z) / math.pi * height)
        offset = (v * width + u) * 4
        colour = rgba[offset:offset + 3]
        peak = max(colour)
        if not peak:
            continue
        lamp = actors.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 500))
        lamp.set_actor_rotation(unreal.MathLibrary.make_rot_from_x(-unreal.Vector(x, y, z)), False)
        part = lamp.light_component
        part.set_editor_property("cast_shadows", False)
        part.set_diffuse_scale(0.)
        part.set_light_source_angle(diameter)
        part.set_light_source_soft_angle(.45 * diameter)
        part.set_light_color(unreal.LinearColor(*[c / peak for c in colour], 1.), True)
        part.set_intensity(4. * (peak / 255.) / (count * light_return))
        used += 1
    return used


def sky_lights(sky: dict, up: list) -> list:
    """look-1's sky as six unshadowed directional lights fixed in the world (a proposal, 12 December 2026): from
    straight up (the up term), straight down (the down term) and four directions round the horizon (the horizon
    term). Each is (toward the light, its colour term, a scale): a matte face turned straight up or down reads the
    sheet's term exactly; the four horizon lights are scaled by pi/4, so a wall at any turn reads the horizon term on
    average (exactly turned to one light it reads 0.79 of it, half-way between two 1.11). Unreal's SkyLight did not
    reach this scene capture (measured: shaded sides black), and a light from the camera cannot reach faces edge on
    to it, as the crate's body seen from the top showed."""
    u = [float(c) for c in up]
    across = [1.0, 0.0, 0.0] if abs(u[0]) < 0.9 else [0.0, 1.0, 0.0]
    dot = sum(a * b for a, b in zip(across, u))
    a = [x - dot * y for x, y in zip(across, u)]
    n = sum(x * x for x in a) ** 0.5
    a = [x / n for x in a]
    b = [u[1] * a[2] - u[2] * a[1], u[2] * a[0] - u[0] * a[2], u[0] * a[1] - u[1] * a[0]]
    quarter = 0.7853981634
    return [(u, sky["up"], 1.0), ([-c for c in u], sky["down"], 1.0),
            (a, sky["horizon"], quarter), ([-c for c in a], sky["horizon"], quarter),
            (b, sky["horizon"], quarter), ([-c for c in b], sky["horizon"], quarter)]


class Job:
    def __init__(self):
        self.t0 = time.time()

    def start(self):
        try:
            self.setup()
            self.capture()
        except Exception:
            OUT.mkdir(parents=True, exist_ok=True)
            (OUT / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")

    def setup(self):
        OUT.mkdir(parents=True, exist_ok=True)
        if ARGS.get("map"):
            self.open_scene()
            return
        loaded: list = []  # each GLB the importer read, hashed from the bytes its meshes are made from
        # Keep imported samples separate from older unversioned test imports. Only the commandlet's
        # private matrix project uses this destination.
        sm, sidecar = import_bundle(ARGS["bundle"], destination="/Game/Greenware/MatrixAssets", loaded=loaded)
        self.sm = sm
        world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
        actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        if isinstance(sm, unreal.SkeletalMesh):  # a skinned asset (M0-20)
            for actor in actors.get_all_level_actors():  # an empty stage: only what Greenware places
                actors.destroy_actor(actor)
            # One actor; each swap slot (M1-51) a component of it that follows the body's pose.
            placed, component, comps = place_character(sm)
            swaps = {name: (mesh, comps[name]) for name, mesh in swap_slot_meshes(sm).items()}
            self.receipt = read_back_skinned(sm, component, sidecar, swaps)
            self.swaps, self.component, self.sidecar = swaps, component, sidecar
            if swaps:
                self.receipt["swap_pipeline"] = unreal.EditorAssetLibrary.get_metadata_tag(sm, "GreenwareSwapPipeline")
        elif isinstance(sm, unreal.Blueprint):  # an asset with moving parts
            for actor in actors.get_all_level_actors():  # an empty stage: only what Greenware places
                actors.destroy_actor(actor)
            placed = actors.spawn_actor_from_object(sm, unreal.Vector(0, 0, 0))
            self.receipt = read_back_assembly(placed, sidecar)
        else:
            self.receipt = self.read_back(sm, sidecar)
            for actor in actors.get_all_level_actors():  # an empty stage: only what Greenware places
                actors.destroy_actor(actor)
            placed = actors.spawn_actor_from_object(sm, unreal.Vector(0, 0, 0))
            self.receipt["sockets"] = sockets_of(placed.get_components_by_class(unreal.StaticMeshComponent))
            self.receipt["names"] = names_of(sm.get_name(), [], sm.static_materials, self.receipt["sockets"],
                                             self.receipt.get("collision", []),
                                             {m for lv in self.receipt["levels"] for m in lv["materials"]})
        self.receipt["loaded"] = loaded
        self.receipt["part_names"] = {str(p["id"]): p["group"] for p in sidecar.get("parts", [])}
        self.camera(world, actors, placed)

    def open_scene(self):
        from greenware_unreal.scene import inspect_scene

        saved = json.loads((OUT / "unreal-scene-map.json").read_text(encoding="utf8"))
        if saved["map"] != ARGS["map"] or saved["pid"] == os.getpid():
            raise ValueError("Reopen the saved level in a different editor process")
        levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        if not levels.load_level(saved["map"]):
            raise RuntimeError("Could not reopen the saved scene map")
        world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
        actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        placed, = [actor for actor in actors.get_all_level_actors()
                   if actor.get_editor_property("actor_guid").to_string() == saved["actor"]]
        self.receipt = inspect_scene(placed)
        if self.receipt != saved["native"]:
            raise ValueError("The saved map changed its meshes, placements or transforms on reopening")
        self.receipt.update(receipt="receipt-1", engine="unreal", engine_version=unreal.SystemLibrary.get_engine_version(),
                            importer=IMPORTER, loaded=saved["loaded"], map=saved["map"], actor=saved["actor"],
                            saved_pid=saved["pid"], reopened_pid=os.getpid())
        self.camera(world, actors, placed)

    def camera(self, world, actors, placed):
        lo, hi = self.receipt["bounds"]["min"], self.receipt["bounds"]["max"]
        centre = unreal.Vector(*[(a + b) / 2 for a, b in zip(lo, hi)])
        radius = max(5.0, math.dist(lo, hi) / 2)
        # front-right and above: in Unreal's frame the asset's front is +Y and its right is -X
        d = unreal.Vector(-0.55, 1.0, 0.6)
        d = d / d.length()
        eye = centre + d * (radius * 3.2)
        sun = actors.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 500),
                                            unreal.Rotator(roll=0, pitch=-50, yaw=215))
        sun.light_component.set_intensity(4.0)
        fill = actors.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 500),
                                             unreal.Rotator(roll=0, pitch=-20, yaw=-60))
        fill.light_component.set_intensity(1.5)
        fill.light_component.set_editor_property("cast_shadows", False)
        self.sun, self.fill, self.placed = sun, fill, placed
        sky = actors.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 0))
        sky.light_component.set_editor_property("source_type", unreal.SkyLightSourceType.SLS_SPECIFIED_CUBEMAP)
        sky.light_component.set_editor_property("lower_hemisphere_is_black", False)
        sky.light_component.set_editor_property("lower_hemisphere_color", unreal.LinearColor(0.35, 0.38, 0.42, 1))
        sky.light_component.set_intensity(1.0)
        sky.light_component.recapture_sky()
        rot = unreal.MathLibrary.find_look_at_rotation(eye, centre)
        cap = actors.spawn_actor_from_class(unreal.SceneCapture2D, eye, rot)
        comp = cap.capture_component2d
        comp.fov_angle = 39.6
        rt = unreal.RenderingLibrary.create_render_target2d(world, SIZE, SIZE, unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB,
                                                            unreal.LinearColor(0.35, 0.38, 0.42, 1))
        comp.texture_target = rt
        comp.capture_source = unreal.SceneCaptureSource.SCS_FINAL_TONE_CURVE_HDR
        comp.capture_every_frame = False
        pp = comp.post_process_settings
        pp.override_auto_exposure_method = True
        pp.auto_exposure_method = unreal.AutoExposureMethod.AEM_MANUAL
        pp.override_auto_exposure_bias = True
        pp.auto_exposure_bias = 1.0
        comp.post_process_settings = pp
        self.world, self.rt, self.capture_component = world, rt, comp

    def capture(self):
        # A scene capture has no player view to stream textures towards. Request all mips on this
        # temporary actor, so packing a tile into a larger texture does not halve its resolution.
        self.placed.prestream_textures(120., True)
        # Shaders compile on demand in the editor; draw once to ask for them, then wait for the
        # compiler and streaming before the picture that counts.
        for _ in range(WAIT_CAPTURES):
            self.capture_component.capture_scene()
            unreal.AutomationLibrary.finish_loading_before_screenshot()
        pixels = unreal.RenderingLibrary.read_render_target(self.world, self.rt, normalize=False)
        write_png(OUT / "picture.png", pixels, SIZE, SIZE)
        self.receipt["picture"] = "picture.png"
        if os.environ.get("GREENWARE_UNREAL_NORMAL_PROBE") == "1":
            self.receipt["normal_probe"] = self.front_normal()
        if getattr(self, "swaps", None):
            # With swap slots (M1-51), a second picture: the first slot shown, every other hidden, at the test
            # clip's last sample, the combined pose.
            names = sorted(self.swaps)
            at = float(self.sidecar["skeleton"]["clip"]["samples_s"][-1])
            followers = [self.swaps[n][1] for n in names]
            pose(self.component, followers, at)
            for n in names[1:]:
                self.swaps[n][1].set_visibility(False, True)
            redraw([self.component] + followers)
            for _ in range(WAIT_CAPTURES):
                self.capture_component.capture_scene()
                unreal.AutomationLibrary.finish_loading_before_screenshot()
            pixels = unreal.RenderingLibrary.read_render_target(self.world, self.rt, normalize=False)
            write_png(OUT / "slots.png", pixels, SIZE, SIZE)
            self.receipt["slots_picture"] = {"file": "slots.png", "shown": names[:1], "hidden": names[1:], "at_s": at}
            # The comparison sheet depicts the complete asset at rest. Restore the hidden
            # components and let Unreal create their render state before sampling the bind pose.
            for comp in followers:
                comp.set_visibility(True, False)
            self.capture_component.capture_scene()
            pose(self.component, followers, 0.0)
            redraw([self.component] + followers)
        self.receipt["renderer"] = f"scene capture, {unreal.SystemLibrary.get_rendering_detail_mode()}"
        # Always there, null when no views were asked: the matrix knows this importer takes part (M2-08).
        self.receipt["sheet_views"] = self.sheet_views() or None
        self.receipt["timing_s"] = round(time.time() - self.t0, 2)
        (OUT / "receipt.json").write_text(json.dumps(self.receipt, indent=2), encoding="utf-8")

    def front_normal(self):
        """Raw world normal at the centre of a front view for opt-in reference surface tests."""
        lo, hi = self.receipt["bounds"]["min"], self.receipt["bounds"]["max"]
        centre = unreal.Vector(*[(a + b) / 2 for a, b in zip(lo, hi)])
        eye = centre + unreal.Vector(0, max(50., math.dist(lo, hi) * 1.6), 0)
        size = 33
        raw = unreal.RenderingLibrary.create_render_target2d(
            self.world, size, size, unreal.TextureRenderTargetFormat.RTF_RGBA16F, unreal.LinearColor(0, 0, 0, 0))
        comp = self.capture_component
        camera = comp.get_owner()
        location, rotation = camera.get_actor_location(), camera.get_actor_rotation()
        source, target = comp.capture_source, comp.texture_target
        try:
            camera.set_actor_location_and_rotation(eye, unreal.MathLibrary.find_look_at_rotation(eye, centre), False, False)
            comp.texture_target = raw
            comp.capture_source = unreal.SceneCaptureSource.SCS_NORMAL
            for _ in range(WAIT_CAPTURES):
                comp.capture_scene()
                unreal.AutomationLibrary.finish_loading_before_screenshot()
            pixels = unreal.RenderingLibrary.read_render_target_raw(self.world, raw, normalize=False)
            sample = pixels[size * size // 2]
            return {"world": [sample.r, sample.g, sample.b], "from": "+Y", "source": "SCS_NORMAL"}
        finally:
            comp.capture_source, comp.texture_target = source, target
            camera.set_actor_location_and_rotation(location, rotation, False, False)

    def sheet_views(self) -> dict:
        """The review sheet's side views, with the sheet's camera and sun as Greenware gives them in Unreal's frame
        and centimetres (sheet-views.json, M2-08): orthographic, level 0 alone, the sun turned to look-1's. The
        colour comes from the tone-mapped capture; the outline from a second capture of the scene's colour, whose
        alpha Unreal fills with one minus the opacity."""
        ask = OUT / "sheet-views.json"
        if not ask.is_file():
            return {}
        spec = json.loads(ask.read_text(encoding="utf-8"))
        size = int(spec["size"])
        def show(level):
            for comp in self.placed.get_components_by_class(unreal.StaticMeshComponent):
                comp.set_forced_lod_model(int(level) + 1)
            for comp in self.placed.get_components_by_class(unreal.SkeletalMeshComponent):
                comp.set_forced_lod(int(level) + 1)
                if len(self.receipt.get("levels", [])) > 1:
                    unreal.GreenwareSkinProbeLibrary.read_skin_level(comp, int(level))

        show(spec["level"])
        toward = unreal.Vector(*spec["sun"])
        self.sun.set_actor_rotation(unreal.MathLibrary.make_rot_from_x(-toward), False)
        # look-1's light, as sheet-views.json gives it. Unreal's light units are not the sheet's: under this capture's
        # fixed exposure a matte surface facing a directional light returns about UNREAL_RETURN * albedo per unit of
        # intensity (measured from the box's pictures, 12 December 2026, a proposal). The sun's intensity is the
        # light's sun_lambert over that. look-1 lights the shaded sides from its sky; neither the sky light nor a
        # fixed fill reaches a side away from the sun in this scene capture. Six broad, world-fixed sources
        # approximate the diffuse term. An HDR capture also needs the reflected sky
        # at grazing angles. Sample it separately so it does not brighten diffuse paint.
        light = spec.get("light")
        # Emission can range from dark paint to several times white on neighbouring pixels.
        # Read scene colour before Unreal's film curve, vignette and lens bloom. Without
        # exposure or tone mapping a Lambertian surface returns 1/pi per unit of intensity.
        raw = any("glow_strength" in m for m in self.receipt.get("materials", {}).values())
        light_return = 1. / math.pi if raw else UNREAL_RETURN
        if light:
            sun_rgb = light["sun_colour"]
            self.sun.light_component.set_light_color(unreal.LinearColor(*sun_rgb, 1.0), True)
            self.sun.light_component.set_intensity(light["sun_lambert"] / light_return)
            self.fill.light_component.set_intensity(0.0)  # the old headlight is not the sheet's sky
            actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
            # set_light_color(..., True): the colour given is linear, and Unreal stores it sRGB-encoded (False stored
            # the linear values as if encoded, which tinted the shaded sides blue).
            reflections = raw and "environment" in light
            for toward, term, scale in sky_lights(light["sky"], light["up"]):
                peak = max(max(term), 1e-6)
                sky = actors.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 500))
                sky.set_actor_rotation(unreal.MathLibrary.make_rot_from_x(-unreal.Vector(*toward)), False)
                sky.light_component.set_editor_property("cast_shadows", False)
                # A patch of sky covers a wide solid angle. A sun-sized source along a principal axis
                # reflects as a white point that fills a glossy face in an orthographic view.
                sky.light_component.set_light_source_angle(85.)
                sky.light_component.set_light_source_soft_angle(65.)
                sky.light_component.set_light_color(unreal.LinearColor(*[c / peak for c in term], 1.0), True)
                sky.light_component.set_intensity(peak * scale / light_return)
                if reflections:
                    sky.light_component.set_specular_scale(0.)
            self.receipt["sheet_light"] = {"sun": "a directional light of sun_lambert / UNREAL_RETURN",
                                           "sky": "six unshadowed directional lights fixed in the world: up, down and "
                                                  "four round the horizon, from the up, down and horizon terms",
                                           "source_angle": 85., "soft_angle": 65.,
                                           "return": light_return,
                                           "tone": "look-1 neutral from HDR" if raw else "Unreal's own tone curve"}
        else:
            self.fill.light_component.set_intensity(1.5)
        comp = self.capture_component
        comp.projection_type = unreal.CameraProjectionMode.ORTHOGRAPHIC
        colour = unreal.RenderingLibrary.create_render_target2d(
            self.world, size, size, unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB, unreal.LinearColor(0, 0, 0, 0))
        if light and reflections:
            self.receipt["sheet_light"]["reflection_samples"] = sky_reflections(actors, light, light_return)
        # Raw scene colour bypasses the editor's final antialiasing pass. At the
        # asset tile size the narrowest trims can miss every centre sample.
        supersample = raw and size <= 256
        if light:
            self.receipt["sheet_light"]["samples"] = 4 if supersample else 1
        edge = size * 2 if supersample else size
        cover = unreal.RenderingLibrary.create_render_target2d(
            self.world, edge, edge, unreal.TextureRenderTargetFormat.RTF_RGBA16F, unreal.LinearColor(0, 0, 0, 1))
        out = {}

        def draw(v, name):
            comp.ortho_width = float(v["height"])
            eye, target, up = (unreal.Vector(*v[k]) for k in ("eye", "target", "up"))
            cap = comp.get_owner()
            cap.set_actor_location_and_rotation(eye, unreal.MathLibrary.make_rot_from_xz(target - eye, up), False, False)
            if not light:
                self.fill.set_actor_rotation(unreal.MathLibrary.make_rot_from_x(target - eye), False)
            for source, rt in ((unreal.SceneCaptureSource.SCS_FINAL_TONE_CURVE_HDR, colour),
                               (unreal.SceneCaptureSource.SCS_SCENE_COLOR_HDR, cover)):
                if raw and rt == colour:
                    continue
                comp.texture_target = rt
                comp.capture_source = source
                for _ in range(WAIT_CAPTURES):
                    comp.capture_scene()
                    unreal.AutomationLibrary.finish_loading_before_screenshot()
            inverse = unreal.RenderingLibrary.read_render_target_raw(self.world, cover, normalize=False)
            if supersample:
                rgb, alpha = _resolve(inverse, size)
            else:
                rgb = ([_display(_neutral(c)) for c in inverse] if raw else
                       unreal.RenderingLibrary.read_render_target(self.world, colour, normalize=False))
                alpha = [max(0, min(255, round((1.0 - c.a) * 255))) for c in inverse]
            write_rgba_png(OUT / name, rgb, alpha, size, size)

        for v in spec["views"]:
            draw(v, spec["file"].format(v["name"]))
            out[v["name"]] = spec["file"].format(v["name"])
        far = spec.get("far")
        if far:  # each far level alone, its LOD forced, through the front view (M1-13), beside level 0's views
            front = next(v for v in spec["views"] if v["name"] == far["view"])
            done = {}
            for k in far["levels"]:
                show(k)
                draw(front, far["file"].format(k))
                done[str(k)] = far["file"].format(k)
            show(spec["level"])
            self.receipt["far_pictures"] = done
        return out

    def read_back(self, sm, sidecar):
        subsystem = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
        box = sm.get_bounding_box()
        lo = [box.min.x, box.min.y, box.min.z]
        hi = [box.max.x, box.max.y, box.max.z]
        levels, objects, level0 = [], [], None
        for lod in range(sm.get_num_lods()):
            build = subsystem.get_lod_build_settings(sm, lod)
            drawn = corners(sm, subsystem.get_num_uv_channels(sm, lod), lod)
            # A level's materials are those its triangles draw with, from the render data. The slot list alone
            # kept a material a far level had dropped (StaticMeshEditorSubsystem has no section count here).
            mats = sorted(set(drawn["material"]))
            entry = {"level": lod, "triangles": sm.get_num_triangles(lod), "materials": mats}
            objects.append({"name": sm.get_name() if lod == 0 else f"{sm.get_name()}_L{lod}", "type": "static mesh lod",
                            **entry, "full_precision_uvs": build.use_full_precision_u_vs,
                            "lightmap_uvs": build.generate_lightmap_u_vs,
                            "uv_channels": subsystem.get_num_uv_channels(sm, lod)})
            if lod > 0:  # level 0's corners are the receipt's own `corners`
                entry["corners"] = drawn
            else:
                level0 = drawn
            levels.append(entry)
        played = gameplay.read_back(sm)
        far = {}
        last = sm.get_num_lods() - 1
        if last > 0:
            far = {"switch": {"view": VIEW, "unit": "screen_size",
                              "values": [float(s) for s in subsystem.get_lod_screen_sizes(sm)][1:],
                              "sphere_radius_cm": sm.get_bounds().sphere_radius,
                              "distance_scale": unreal.SystemLibrary.get_console_variable_float_value(
                                  "r.StaticMeshLODDistanceScale")}}
        return {
            "receipt": "receipt-1", "engine": "unreal",
            "engine_version": unreal.SystemLibrary.get_engine_version(), "importer": IMPORTER,
            "asset": sm.get_name(), "levels": levels, "objects": objects,
            "bounds": {"min": lo, "max": hi}, "nanite": subsystem.get_nanite_settings(sm).enabled,
            "corners": level0,
            "two_sided": two_sided(sm),
            "materials": materials_of(sm.static_materials, {m for lv in levels for m in lv["materials"]}),
            "bound": bound_of(sm.static_materials, {m for lv in levels for m in lv["materials"]}),
            "role_list": role_list(),
            **{k: v for k, v in played.items() if k != "project_shapes"},
            "picture": "", "renderer": "", **far,
            "skipped": [f"project:{ns}" for ns in sorted(played["gameplay"].get("project", {}))],
        }


def save_scene():
    from greenware_unreal.scene import import_scene, inspect_scene

    levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not levels.new_level(ARGS["map"]):
        raise RuntimeError("Could not start the new scene map")
    loaded = []
    actor = import_scene(ARGS["bundle"], loaded=loaded)
    native = inspect_scene(actor)
    if not levels.save_current_level():
        raise RuntimeError("Could not save the scene map")
    (OUT / "unreal-scene-map.json").write_text(json.dumps({"native": native, "loaded": loaded, "pid": os.getpid(),
        "map": ARGS["map"], "actor": actor.get_editor_property("actor_guid").to_string()}), encoding="utf8")


if ARGS.get("save"):
    try:
        save_scene()
    except Exception:
        (OUT / "error.txt").write_text(traceback.format_exc(), encoding="utf8")
else:
    Job().start()
