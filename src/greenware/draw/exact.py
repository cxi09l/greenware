"""Exact edge modifiers. Never import the kernel for ordinary shapes.

Use millimetres inside OCCT. Each edge is classified in its operand's frame
before placement, by the outward normals on the two faces. Turn a whole tree
into one solid before tessellating; a nested Boolean never cuts triangles.
"""
from __future__ import annotations

import math

import numpy as np

from greenware.draw.mesh import Mesh, place
from greenware.errors import Fault, GreenwareError, inside
from greenware.record.limits import LIMITS

MM = 1000.
DETAIL = (.32, .61, 1.10)


def _each(shape, kind):
    from OCP.TopExp import TopExp_Explorer

    scan = TopExp_Explorer(shape, kind)
    while scan.More():
        yield scan.Current()
        scan.Next()


def _axis(name):
    vector = [0., 0., 0.]
    vector["xyz".index(name[1])] = 1. if name[0] == "+" else -1.
    return vector


def _placed(solid, node):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf

    if node.get("at") is None and node.get("turn") is None:
        return solid
    frame = place(node.get("at"), node.get("turn"))
    frame[:3, 3] *= MM
    t = gp_Trsf()
    t.SetValues(*frame[:3].ravel())
    return BRepBuilderAPI_Transform(solid, t, True).Shape()


def _valid(solid):
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopAbs import TopAbs_SOLID

    return (not solid.IsNull() and any(_each(solid, TopAbs_SOLID))
            and BRepCheck_Analyzer(solid).IsValid())


def _base(node):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeSphere
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

    kind, p = node["kind"], node["params"]
    if kind == "box":
        sizes = [MM * v for v in p["size"]]
        return BRepPrimAPI_MakeBox(gp_Pnt(*(-v / 2 for v in sizes)), *sizes).Shape()
    if kind == "sphere":
        return BRepPrimAPI_MakeSphere(MM * p["radii"][0]).Shape()
    if kind in ("cylinder", "capsule"):
        length, r = MM * p["length"], MM * p["radius"]
        unit = np.asarray(_axis(p["axis"]))
        margin = r if kind == "capsule" else 0.
        if length == 2 * margin:
            return BRepPrimAPI_MakeSphere(gp_Pnt(*(unit * r)), r).Shape()
        axis = gp_Ax2(gp_Pnt(*(unit * margin)), gp_Dir(*unit))
        body = BRepPrimAPI_MakeCylinder(axis, r, length - 2 * margin).Shape()
        if margin:
            for h in (margin, length - margin):
                end = BRepPrimAPI_MakeSphere(gp_Pnt(*(unit * h)), r).Shape()
                body = BRepAlgoAPI_Fuse(body, end).Shape()
        return body
    if kind == "bevel":
        inner, = node["operands"]
        source = _base(inner)
        up = _axis(inner["params"].get("axis", "+z"))
        return _placed(_treat(source, up, p), inner)
    method = {"join": BRepAlgoAPI_Fuse, "cut": BRepAlgoAPI_Cut, "intersect": BRepAlgoAPI_Common}[kind]
    for i, child in enumerate(node["operands"]):
        with inside(f"shape {i + 1} of the {kind}"):
            part = _placed(_base(child), child)
            if i == 0:
                base = part
                continue
            builder = method(base, part)
            if builder.IsDone():
                builder.SimplifyResult()
                base = builder.Shape()
                if _valid(base):
                    continue
            raise Fault(f"the exact {kind} leaves no valid solid",
                        "Check that the operands overlap and leave some thickness, then build again.")
    return base


def _edges(solid, up, group, angle):
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.gp import gp_Pnt, gp_Vec
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopoDS import TopoDS

    # Pair the two uses of an edge. Skip a closed surface's own seam and its poles.
    pending = {}
    for raw in _each(solid, TopAbs_FACE):
        face = TopoDS.Face(raw)
        for use in _each(face, TopAbs_EDGE):
            edge = TopoDS.Edge(use)
            if BRep_Tool.Degenerated_s(edge):
                continue
            bucket = pending.setdefault(hash(edge), [])
            match = next((i for i, (other, _) in enumerate(bucket) if other.IsSame(edge)), None)
            if match is None:
                bucket.append((edge, face))
                continue
            other, adjacent = bucket.pop(match)
            if adjacent.IsSame(face):
                continue
            curve = BRepAdaptor_Curve(edge)
            mid = (curve.FirstParameter() + curve.LastParameter()) / 2
            tangent = curve.DN(mid, 1)
            if edge.Orientation() == TopAbs_REVERSED:
                tangent.Reverse()
            normals = []
            for e, f in ((edge, face), (other, adjacent)):
                uv = BRep_Tool.CurveOnSurface_s(e, f, 0., 0.).Value(mid)
                n = gp_Vec()
                BRepGProp_Face(f).Normal(uv.X(), uv.Y(), gp_Pnt(), n)
                n.Normalize()
                normals.append(n)
            a, b = normals
            if a.Dot(b) > math.cos(math.radians(angle)) + 1e-8 or a.Crossed(b).Dot(tangent) <= 0.:
                continue
            x, y = (np.dot(n.Coord(), up) for n in normals)
            limit = math.sqrt(.5) + 1e-9
            if {"all": True, "top": (x > limit) != (y > limit),
                "bottom": (x < -limit) != (y < -limit),
                "sides": abs(x) <= limit and abs(y) <= limit}[group]:
                yield edge


def _treat(source, up, p):
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet

    operation = p["exact"]
    fillet = operation == "fillet"
    setting = "radius" if fillet else "width"
    edges = list(_edges(source, up, p["edges"], p["angle"]))
    if not edges:
        raise Fault(f"{operation} found no outward edges for edges={p['edges']!r} at {p['angle']:g} degrees",
                    f"Use {operation} with edges='all' and angle=30, or remove it if the solid is already smooth.")
    if len(edges) > LIMITS["bevel_edges"]:
        raise Fault(f"{operation} selects {len(edges)} edges, above {LIMITS['bevel_edges']}",
                    "Select fewer edges or split the part.")

    def attempt(width, *, confirm=False):
        editor = (BRepFilletAPI_MakeFillet if fillet else BRepFilletAPI_MakeChamfer)(source)
        try:
            for edge in edges:
                editor.Add(width * MM, edge)
            editor.Build()
            if editor.IsDone() and _valid(result := editor.Shape()):
                if confirm:
                    # An exact shape can collapse at a curved trim on export.
                    # Confirm even the coarsest mesh before quoting a remedy.
                    for detail in range(len(DETAIL)):
                        _triangles(result, detail)
                return result
        except (RuntimeError, ArithmeticError, ValueError):
            pass
        return None

    width = p["width"]
    changed = attempt(width)
    if changed is not None:
        return changed
    least = LIMITS["bevel_least_m"]
    message = f"{operation} {setting} {width:g} m does not fit {len(edges)} selected edges"
    if width > least and attempt(least) is not None:
        low, high = least, width
        for _ in range(32):
            if high - low < low * .0001:
                break
            mid = math.sqrt(low * high)
            if attempt(mid) is not None:
                low = mid
            else:
                high = mid
        step = 10. ** (math.floor(math.log10(low)) - 3)
        choice = max(least, float(f"{math.floor(low / step) * step:.4g}"))
        if attempt(choice, confirm=True) is None:
            low, high = least, choice
            for _ in range(16):
                mid = (low + high) / 2
                if attempt(mid, confirm=True) is not None:
                    low = mid
                else:
                    high = mid
            choice = float(f"{low:.6g}")
        if attempt(choice, confirm=True) is not None:
            raise Fault(f"{message}. Largest tested {setting} that fits is {choice:g} m",
                        f"Use {setting}={choice:g} in {operation} and build again.")
    raise Fault(message, f"Select a different edge set in {operation} or leave it out, then build again.")


def draw_exact(shape, level):
    from greenware.record.schema import ShapeRecord, check_exact

    check_exact(ShapeRecord.model_validate(shape))
    try:
        import OCP  # noqa: F401
    except (ImportError, OSError) as exc:
        raise GreenwareError("MISSING_PACKAGE", "Exact fillets and chamfers need the optional solids kernel.",
                             "In the checkout run uv sync --all-groups --extra solids, or use bevel instead.") from exc
    try:
        solid = _base(shape)
        result = _triangles(solid, min(level, len(DETAIL) - 1))
    except Fault:
        raise
    except (RuntimeError, ArithmeticError, ValueError) as error:
        raise Fault(f"Exact solid could not be drawn ({type(error).__name__}).",
                    "Check the cut dimensions and edge radius, or use a mesh bevel.") from error
    if shape.get("at") is not None or shape.get("turn") is not None:
        result = result.transformed(place(shape.get("at"), shape.get("turn")))
    return result


def _diagonals(data, indices, metric):
    """Give each face one constrained Delaunay triangulation.

    A circular cap admits many equally good diagonals. OCCT may choose differently
    on another host. Preserve the sampled boundary and interior points, flip only
    edges inside a convex quadrilateral and settle ties by endpoint coordinates.
    Integer predicates on the exported UV grid give a consistent answer.
    """
    xy = [tuple(row) for row in np.rint(data[:, 6:] * metric * 1_000_000).astype(np.int64).tolist()]
    normals = data[:, 3:6]

    def turn(i, j, k):
        x, y = xy[i]
        u, v = xy[j]
        r, s = xy[k]
        return (u - x) * (s - y) - (v - y) * (r - x)

    def replace(i, j, a, b):
        orient = turn(i, j, a)
        if not orient or orient * turn(i, j, b) >= 0 or turn(a, b, i) * turn(a, b, j) >= 0:
            return False
        # A new chord across a curved trim can cut through the surface or
        # duplicate an edge of the adjacent face. Keep the sampled resolution.
        if normals[a] @ normals[b] + 1.e-5 < normals[i] @ normals[j]:
            return False
        x, y = xy[b]
        ax, ay = xy[i][0] - x, xy[i][1] - y
        bx, by = xy[j][0] - x, xy[j][1] - y
        cx, cy = xy[a][0] - x, xy[a][1] - y
        det = ((ax * ax + ay * ay) * (bx * cy - by * cx)
               + (bx * bx + by * by) * (cx * ay - cy * ax)
               + (cx * cx + cy * cy) * (ax * by - ay * bx))
        if det:
            return (det > 0) == (orient > 0)
        return sorted((xy[a], xy[b])) < sorted((xy[i], xy[j]))

    # Both orientations of an internal edge have an opposite corner. A
    # boundary edge has only one, so no flip crosses a trim or UV seam.
    adjacent = {}
    pending = []

    def triangle(i, j, k):
        for u, v, w in ((i, j, k), (j, k, i), (k, i, j)):
            adjacent[u, v] = w
            if (v, u) in adjacent:
                pending.append((u, v))

    for corners in indices.tolist():
        triangle(*corners)
    while pending:
        i, j = pending.pop()
        a, b = adjacent.get((i, j)), adjacent.get((j, i))
        if a is None or b is None or not replace(i, j, a, b):
            continue
        del adjacent[i, j], adjacent[j, i]
        triangle(a, b, j)
        triangle(b, a, i)
    result = [(i, j, k) for (i, j), k in adjacent.items() if i < j and i < k]
    if len(result) != len(indices):
        raise Fault("Solid face has inconsistent triangulation.", "Move the cut away from a touching edge.")
    return np.array(result, dtype=np.int64).reshape(-1, 3)


def _face(face):
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.gp import gp_Pnt, gp_Vec
    from OCP.TopAbs import TopAbs_REVERSED
    from OCP.TopLoc import TopLoc_Location

    location = TopLoc_Location()
    poly = BRep_Tool.Triangulation_s(face, location)
    if poly is None or not poly.HasUVNodes():
        raise Fault("A solid face could not be tessellated.", "Reduce the edge radius or simplify the cut.")
    transform = location.Transformation()
    surface = BRepGProp_Face(face)
    rows = []
    for i in range(1, poly.NbNodes() + 1):
        p = poly.Node(i).Transformed(transform)
        u, v = poly.UVNode(i).Coord()
        n = gp_Vec()
        surface.Normal(u, v, gp_Pnt(), n)
        rows.append((*p.Coord(), *n.Coord(), u, v))
    data = np.array(rows, dtype=np.float64)
    data[:, :3] /= MM
    coords = data[:, 6:]
    lo, hi = coords.min(axis=0), coords.max(axis=0)
    extent = np.maximum(hi - lo, 1.e-15)
    du, dv = gp_Vec(), gp_Vec()
    BRepAdaptor_Surface(face).D1(*((lo + hi) * .5), gp_Pnt(), du, dv)
    # Keep a long, narrow cylinder narrow when choosing diagonals. Normalized
    # texture coordinates alone would treat every face as a square.
    metric = np.array([du.Magnitude(), dv.Magnitude()]) * extent
    metric = np.maximum(np.rint(metric / max(metric.max(), 1.e-15) * 1_000_000), 1.)
    coords -= lo
    coords /= extent
    tris = np.array([poly.Triangle(i).Get() for i in range(1, poly.NbTriangles() + 1)], dtype=np.int64) - 1
    if face.Orientation() == TopAbs_REVERSED:
        tris = tris[:, [0, 2, 1]]
    normals = data[:, 3:6]
    length = np.linalg.norm(normals, axis=1)
    poles = length < 1.e-12
    if poles.any():
        corners = data[tris, :3]
        cross = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        for i in np.flatnonzero(poles):
            normals[i] = cross[(tris == i).any(axis=1)].sum(axis=0)
        length = np.linalg.norm(normals, axis=1)
    if not np.all(np.isfinite(data)) or (length == 0).any():
        raise Fault("A solid face has no well-defined normal.", "Choose a smaller radius or move the cut.")
    normals /= length[:, None]
    # OCCT's last bits differ across standard libraries. Keep the same grid as
    # the mesh bevel and explicitly turn negative zero into positive zero.
    data[:, :3] = np.round(data[:, :3], 9) + 0.
    data[:, 3:] = np.round(data[:, 3:], 6) + 0.
    tris = _diagonals(data, tris, metric)
    # A spherical pole can appear twice with different UVs. Discard only
    # zero-length sides, then check the resulting closed surface as a whole.
    corners = data[tris, :3]
    keep = (corners != np.roll(corners, 1, axis=1)).any(axis=2).all(axis=1)
    return data, tris[keep]


def _triangles(solid, level):
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepTools import BRepTools
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopoDS import TopoDS
    from greenware.draw.solids import to_manifold

    angle = DETAIL[level]
    BRepTools.Clean_s(solid)
    tessellator = BRepMesh_IncrementalMesh(solid, 4 * angle * angle, False, angle, False)
    if not tessellator.IsDone():
        raise Fault("The exact solid could not be tessellated.", "Thicken the narrowest part or use bevel.")
    vertices, triangles = [], []
    count = total = 0
    for raw in _each(solid, TopAbs_FACE):
        data, indices = _face(TopoDS.Face(raw))
        total += len(indices)
        if total > LIMITS["part_triangles"]:
            raise Fault(f"Exact solid exceeds {LIMITS['part_triangles']:,} triangles.",
                        "Split the solid into parts or reduce its number of cut edges.")
        vertices.append(data)
        triangles.append(indices + count)
        count += len(data)
    data = np.concatenate(vertices)[np.concatenate(triangles)]
    points, lookup = np.unique(data.reshape(-1, 8), axis=0, return_inverse=True)
    indices = lookup.reshape(-1, 3)
    # Canonicalize starting corners without reversing winding, then order the faces.
    indices = np.take_along_axis(indices, (indices.argmin(axis=1)[:, None] + np.arange(3)) % 3, axis=1)
    indices = indices[np.lexsort(indices.T[::-1])]
    out = Mesh(points[:, :3].copy(), points[:, 3:6].copy(), points[:, 6:].copy(), indices.astype(np.uint32))
    _verify_export(out)
    solid = to_manifold(out)
    if solid.is_empty() or solid.volume() <= 0:
        raise Fault("The exact solid collapsed when tessellated.", "Move the cuts apart or make the solid thicker.")
    return out


def _verify_export(mesh):
    from greenware.draw.kinds import _against_normals

    positions = mesh.positions.astype(np.float32)
    _, ids = np.unique(positions, axis=0, return_inverse=True)
    triangles = ids.ravel()[mesh.indices].astype(np.int64)
    next_corner = np.roll(triangles, -1, axis=1)
    size = len(positions)
    forward = np.sort((triangles * size + next_corner).ravel())
    backward = np.sort((next_corner * size + triangles).ravel())
    if (np.any(forward[1:] == forward[:-1]) or not np.array_equal(forward, backward)
            or len(_against_normals(positions, mesh.normals, mesh.indices))):
        raise Fault("The exact solid has a split or reversed triangle at game precision.",
                    "Move touching edges apart or reduce the edge treatment, then rebuild.")
