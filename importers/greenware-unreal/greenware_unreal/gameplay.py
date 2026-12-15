"""Collision and gameplay data on a Greenware static mesh in Unreal 5.9 (M0-19).

- Collision becomes the mesh's simple collision, natively: a box a KBoxElem, a capsule a KSphylElem (along its
  own Z; its length is the line between the sphere centres, as the sidecar's), and a hull a KConvexElem made by
  Geometry Script from the hull's corners, unsimplified. Each of Greenware's shapes is named greenware_<group>.
  Any other shape is the project's: a reimport replaces Greenware's and keeps the project's.
- The mass sets the body's mass override. Greenware records the mass it set (asset metadata GreenwareMassKg);
  a reimport changes the override only while it still holds that value, so a mass the project set stays.
- Surface names and the project's own data have no native place without the project's own physical materials,
  so they are kept as data: asset metadata GreenwareSurface and GreenwareProject, as JSON.
Program (x, y, z) metres is Unreal (100x, -100y, 100z) centimetres: a mirror, so a box's third axis turns
round, which leaves the box the same.
"""
from __future__ import annotations

import json

import unreal

COMPONENT_TAG = "greenware_collider:"
PREFIX = "greenware_"  # Greenware's own shapes are named greenware_<group>
MASS_TAG, SURFACE_TAG, PROJECT_TAG = "GreenwareMassKg", "GreenwareSurface", "GreenwareProject"
KINDS = ("box_elems", "sphyl_elems", "convex_elems", "sphere_elems", "tapered_capsule_elems", "level_set_elems",
         "skinned_level_set_elems", "ml_level_set_elems", "skinned_triangle_mesh_elems")
GS = unreal.GeometryScript_Collision


def to_unreal_point(p) -> unreal.Vector:
    return unreal.Vector(100.0 * p[0], -100.0 * p[1], 100.0 * p[2])


def _direction(p) -> unreal.Vector:
    return unreal.Vector(p[0], -p[1], p[2])


def _ours(elem) -> bool:
    return str(elem.get_editor_property("name")).startswith(PREFIX)


def _box(s: dict) -> unreal.KBoxElem:
    e = unreal.KBoxElem()
    e.set_editor_property("name", PREFIX + s["group"])
    e.set_editor_property("center", to_unreal_point(s["center"]))
    e.set_editor_property("rotation", unreal.MathLibrary.make_rot_from_xy(_direction(s["axes"][0]),
                                                                          _direction(s["axes"][1])))
    for key, size in zip(("x", "y", "z"), s["size"]):
        e.set_editor_property(key, 100.0 * size)
    return e


def _capsule(s: dict) -> unreal.KSphylElem:
    e = unreal.KSphylElem()
    e.set_editor_property("name", PREFIX + s["group"])
    e.set_editor_property("center", to_unreal_point(s["center"]))
    e.set_editor_property("rotation", unreal.MathLibrary.make_rot_from_z(_direction(s["axis"])))
    e.set_editor_property("radius", 100.0 * s["radius"])
    e.set_editor_property("length", 100.0 * s["length"])
    return e


def set_shape_component(component, shape: dict) -> None:
    """A native primitive for an assembly whose root has no mesh and cannot carry simple collision."""
    if shape["shape"] == "box":
        element = _box(shape)
        component.set_box_extent(unreal.Vector(*(element.get_editor_property(axis) / 2 for axis in ("x", "y", "z"))))
    else:
        element = _capsule(shape)
        radius = element.get_editor_property("radius")
        component.set_capsule_size(radius, radius + element.get_editor_property("length") / 2)
    component.set_editor_property("relative_location", element.get_editor_property("center"))
    component.set_editor_property("relative_rotation", element.get_editor_property("rotation"))
    component.set_collision_profile_name("BlockAll")
    component.set_editor_property("component_tags", [unreal.Name(COMPONENT_TAG + shape["name"])])


def in_node_frame(s: dict, frame: unreal.Transform) -> dict:
    """Convert an authored box or capsule from asset rest into the mesh hosting the joint."""
    def to_program(v):
        return [v.x, -v.y, v.z]

    center = frame.inverse_transform_location(to_unreal_point(s["center"]))
    origin = frame.inverse_transform_location(unreal.Vector())
    def direction(p):
        return to_program(frame.inverse_transform_location(_direction(p)) - origin)

    placed = {**s, "center": [x / 100 for x in to_program(center)]}
    if s["shape"] == "box":
        placed["axes"] = [direction(axis) for axis in s["axes"]]
    else:
        placed["axis"] = direction(s["axis"])
    return placed


def _hull(s: dict):
    """The hull of the shape's corners, as Geometry Script makes it: one hull, not simplified."""
    mesh = unreal.DynamicMesh()
    for p in s["points"]:
        unreal.GeometryScript_MeshEdits.add_vertex_to_mesh(mesh, to_unreal_point(p))
    for i in range(1, len(s["points"]) - 1):  # a fan: only the corners matter to the hull
        unreal.GeometryScript_MeshEdits.add_triangle_to_mesh(mesh, unreal.IntVector(0, i, i + 1))
    o = unreal.GeometryScriptCollisionFromMeshOptions()
    o.method = unreal.GeometryScriptCollisionGenerationMethod.CONVEX_HULLS
    o.max_convex_hulls_per_mesh = 1
    o.simplify_hulls = False
    o.auto_detect_boxes = o.auto_detect_spheres = o.auto_detect_capsules = False
    o.remove_fully_contained_shapes = False
    o.emit_transaction = False
    simple = GS.generate_collision_from_mesh(mesh, o)
    if GS.get_simple_collision_shape_count(simple) != 1:
        raise RuntimeError(f"Unreal could not make one convex hull for {s['group']}")
    return simple


def state(sm) -> dict:
    """The tags an update may change, to put back if it fails. (The collision and mass come back from the
    importer's backup copy of the mesh: Unreal hands back views of a mesh's own values, not copies.)"""
    return {t: unreal.EditorAssetLibrary.get_metadata_tag(sm, t) for t in (MASS_TAG, SURFACE_TAG, PROJECT_TAG)}


def restore(sm, tags: dict, backup) -> None:
    """Put back the simple collision and mass from `backup`, a copy of the mesh made before the update, and
    the tags. A body setup the failed update made is emptied."""
    bs = sm.get_editor_property("body_setup")
    old = backup.get_editor_property("body_setup")
    if bs is not None:
        bs.set_editor_property("agg_geom", old.get_editor_property("agg_geom") if old is not None
                               else unreal.KAggregateGeom())
        bs.set_editor_property("default_instance", old.get_editor_property("default_instance") if old is not None
                               else unreal.BodyInstance())
    _tags(sm, tags)


def _tags(sm, tags: dict) -> None:
    for tag, value in tags.items():
        if value:
            unreal.EditorAssetLibrary.set_metadata_tag(sm, tag, value)
        else:
            unreal.EditorAssetLibrary.remove_metadata_tag(sm, tag)


def apply(sm, sidecar: dict) -> list:
    """Set the sidecar's collision and gameplay data on the static mesh. Returns what it skipped."""
    g = sidecar.get("gameplay", {})
    shapes = g.get("collision", [])
    bs = sm.get_editor_property("body_setup")
    had_ours = bs is not None and any(_ours(e) for k in KINDS for e in bs.get_editor_property("agg_geom")
                                      .get_editor_property(k))
    if shapes or had_ours:
        kept = {k: [e for e in bs.get_editor_property("agg_geom").get_editor_property(k) if not _ours(e)]
                for k in KINDS} if bs is not None else {k: [] for k in KINDS}
        simple = unreal.GeometryScriptSimpleCollision()
        hulls = [s for s in shapes if s["shape"] == "hull"]
        for s in hulls:
            simple = GS.combine_simple_collision(simple, _hull(s))
        options = unreal.GeometryScriptSetSimpleCollisionOptions()
        options.emit_transaction = False
        GS.set_simple_collision_of_static_mesh(simple, sm, options)  # makes the body setup if there is none
        bs = sm.get_editor_property("body_setup")
        agg = bs.get_editor_property("agg_geom")
        convex = list(agg.get_editor_property("convex_elems"))
        if len(convex) != len(hulls):
            raise RuntimeError(f"Unreal made {len(convex)} convex hulls for {len(hulls)}")
        for e, s in zip(convex, hulls):
            e.set_editor_property("name", PREFIX + s["group"])
        made = {"box_elems": [_box(s) for s in shapes if s["shape"] == "box"],
                "sphyl_elems": [_capsule(s) for s in shapes if s["shape"] == "capsule"], "convex_elems": convex}
        for k in KINDS:
            agg.set_editor_property(k, made.get(k, []) + kept[k])
        bs.set_editor_property("agg_geom", agg)
    _mass(sm, g.get("mass_kg"))
    tags = {SURFACE_TAG: json.dumps(g["surface"], sort_keys=True) if g.get("surface") else "",
            PROJECT_TAG: json.dumps(g["project"], sort_keys=True) if g.get("project") else ""}
    _tags(sm, tags)
    return [f"project:{ns}" for ns in sorted(g.get("project", {}))]


def _mass(sm, mass) -> None:
    """The mass override follows the bundle while it holds the mass Greenware last set (or none it set)."""
    recorded = unreal.EditorAssetLibrary.get_metadata_tag(sm, MASS_TAG)
    bs = sm.get_editor_property("body_setup")
    if bs is None:
        if mass is None:
            return
        GS.set_simple_collision_of_static_mesh(unreal.GeometryScriptSimpleCollision(), sm,
                                               unreal.GeometryScriptSetSimpleCollisionOptions())
        bs = sm.get_editor_property("body_setup")
    di = bs.get_editor_property("default_instance")
    on, value = di.get_editor_property("override_mass"), di.get_editor_property("mass_in_kg_override")
    ours = (not on and not recorded) or (on and recorded and abs(value - float(recorded)) <= 1e-6 * max(1.0, value))
    if not ours:
        return  # the project's own mass stays
    if mass is None:
        if recorded:
            di.set_editor_property("override_mass", False)
            unreal.EditorAssetLibrary.remove_metadata_tag(sm, MASS_TAG)
    else:
        di.set_editor_property("override_mass", True)
        di.set_editor_property("mass_in_kg_override", float(mass))
        stored = di.get_editor_property("mass_in_kg_override")
        unreal.EditorAssetLibrary.set_metadata_tag(sm, MASS_TAG, repr(float(stored)))
    bs.set_editor_property("default_instance", di)


# --- reading back, for the receipt ---

def _triangulated(elem, kind: str) -> list:
    """One shape's corners as Unreal itself triangulates it, in the mesh's frame (cm)."""
    holder = unreal.StaticMesh()
    bs = unreal.BodySetup(outer=holder)
    holder.set_editor_property("body_setup", bs)
    one = unreal.KAggregateGeom()
    one.set_editor_property(kind, [elem])
    bs.set_editor_property("agg_geom", one)
    simple = GS.get_simple_collision_from_static_mesh(holder)
    mesh = unreal.DynamicMesh()
    unreal.GeometryScript_Primitives.append_simple_collision_shapes(
        mesh, unreal.GeometryScriptPrimitiveOptions(), unreal.Transform(), simple,
        unreal.GeometryScriptSimpleCollisionTriangulationOptions())
    q = unreal.GeometryScript_MeshQueries
    out = []
    for i in range(q.get_vertex_count(mesh)):
        r = q.get_vertex_position(mesh, i)
        out += [[v.x, v.y, v.z] for v in (r if isinstance(r, tuple) else (r,)) if isinstance(v, unreal.Vector)]
    return out


def _unique(points: list, places: int = 4) -> list:
    return [list(p) for p in sorted({tuple(round(c, places) for c in p) for p in points})]


def _capsule_back(points: list) -> tuple:
    """A capsule's sphere centres and radius from Unreal's own triangulation of it: its two poles are the
    farthest pair of corners; the radius is the farthest any corner is from the line through them; each sphere
    centre is a radius in from its pole."""
    best, pair = -1.0, (points[0], points[0])
    for i, a in enumerate(points):
        for b in points[i + 1:]:
            d = sum((x - y) ** 2 for x, y in zip(a, b))
            if d > best:
                best, pair = d, (a, b)
    a, b = pair
    length = best ** 0.5
    u = [(y - x) / length for x, y in zip(a, b)]

    def off(p):
        t = sum((pc - ac) * uc for pc, ac, uc in zip(p, a, u))
        return sum((pc - ac - t * uc) ** 2 for pc, ac, uc in zip(p, a, u)) ** 0.5

    r = max(off(p) for p in points)
    return [[ac + r * uc for ac, uc in zip(a, u)], [bc - r * uc for bc, uc in zip(b, u)]], r


def read_back(sm) -> dict:
    """The receipt's collision (Greenware's shapes, as Unreal triangulates each) and gameplay data."""
    bs = sm.get_editor_property("body_setup")
    shapes, project = [], 0
    if bs is not None:
        agg = bs.get_editor_property("agg_geom")
        for kind, shape in (("box_elems", "box"), ("sphyl_elems", "capsule"), ("convex_elems", "hull")):
            for e in agg.get_editor_property(kind):
                if not _ours(e):
                    project += 1
                    continue
                entry = {"group": str(e.get_editor_property("name"))[len(PREFIX):], "shape": shape,
                         "type": type(e).__name__}
                entry["name"] = entry["group"]
                points = _unique(_triangulated(e, kind))
                box = points
                if shape == "box":
                    entry["corners"] = points
                elif shape == "capsule":
                    # A triangulated capsule's box falls short of its round sides: use its centres and radius.
                    entry["ends"], entry["radius"] = _capsule_back(points)
                    box = [[c + s * entry["radius"] for c in p] for p in entry["ends"] for s in (-1, 1)]
                else:
                    entry["points"] = points
                entry["bounds"] = {"min": [min(p[i] for p in box) for i in range(3)],
                                   "max": [max(p[i] for p in box) for i in range(3)]}
                shapes.append(entry)
        project += sum(len(agg.get_editor_property(k)) for k in KINDS[3:])
    gameplay = {"kept": {}}
    if shapes:
        gameplay["kept"]["collision"] = "native"
    if bs is not None:
        di = bs.get_editor_property("default_instance")
        if di.get_editor_property("override_mass"):
            gameplay["mass_kg"] = di.get_editor_property("mass_in_kg_override")
            gameplay["kept"]["mass_kg"] = "native"
    for tag, key in ((SURFACE_TAG, "surface"), (PROJECT_TAG, "project")):
        value = unreal.EditorAssetLibrary.get_metadata_tag(sm, tag)
        if value:
            gameplay[key] = json.loads(value)
            gameplay["kept"][key] = "data"
    return {"collision": shapes, "gameplay": gameplay, "project_shapes": project}
