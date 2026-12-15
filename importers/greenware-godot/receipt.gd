extends SceneTree

const GreenwareBundle = preload("res://addons/greenware/greenware_bundle.gd")
const SceneImporter = preload("res://addons/greenware/greenware_scene.gd")
## Run headless: imports a bundle with greenware-godot and reads it back into a receipt.
##   godot --headless --path <project> --script res://receipt.gd -- <bundle> <out>
## With --picture (not headless), it also draws one picture and saves it as picture.png.

var _out := ""
var _frames := 0
var _picture := false
var _receipt := {}
var _node: Node3D
# The skin's receipt (M0-20) comes from the windowed picture run, after the picture: Godot bakes a skinned mesh
# only with a renderer, and the pose a seek sets is skinned on the next frame.
var _skin := {}
var _step := -2
var _player: AnimationPlayer
var _mesh: MeshInstance3D
var _skinned: Array = []  # the asset's own skinned mesh, then each swap slot's (M1-51), by name
var _skeleton: Skeleton3D
var _distant: Array = []
# The review sheet's views (M2-08): drawn after the picture, one every few frames, into a clear SubViewport.
var _sun: DirectionalLight3D
var _env: Environment
var _sheet_light := {}  # how Godot lit the sheet's views, for the receipt
var _sheet := {}
var _sheet_at := -1
var _sheet_wait := 0
var _sheet_done := {}
var _far_at := -1  # each far level drawn alone through the front view (sheet-views.json "far", M1-13)
var _far_done := {}
var _sheet_port: SubViewport
var _sheet_cam: Camera3D


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var bundle: String = args[0]
	_out = args[1]
	_picture = args.has("--picture")
	DirAccess.make_dir_recursive_absolute(_out)
	for file in DirAccess.get_files_at(bundle):
		if file.ends_with(".scene.gw.json"):
			_scene(bundle)
			return
	var node := GreenwareBundle.import_bundle(bundle)
	if node == null:
		quit(1)  # the importer pushed the reason; no receipt is written
		return
	root.add_child(node)
	_node = node
	_receipt = _read_back(node)
	_receipt["corners"] = _corners(node)
	_receipt["two_sided"] = _two_sided(node)
	_receipt["materials"] = _materials(node)
	_receipt["bound"] = _bound(node)
	_receipt["role_list"] = {}  # the project's own materials by role, as the importer reads them
	var listed := GreenwareBundle._roles()
	for name in listed:
		if listed[name] is Material:
			_receipt["role_list"][name] = listed[name].resource_path
	_receipt["joints"] = _joints(node)
	_receipt["sockets"] = _sockets(node)
	_receipt["collision"] = _collision(node)
	_receipt["gameplay"] = _gameplay(node)
	var states: Array = node.get_meta("greenware_sidecar").get("gameplay", {}).get("damage", [])
	if not states.is_empty():
		var history := [_damage(node)]
		for state in states + [states[0]]:
			if not GreenwareBundle.set_damage(node, state["name"]):
				quit(1)
				return
			history.append(_damage(node))
		_receipt["damage"] = history
	_receipt["names"] = _names(node)
	_receipt["loaded"] = GreenwareBundle.loaded.duplicate(true)  # each GLB the importer loaded, hashed in Godot
	for ns in _receipt["gameplay"].get("project", {}):
		_receipt["skipped"].append("project:" + ns)
	var last := _level_count(node) - 1
	if last > 0:
		_receipt["switch"] = _switch(node, last)
	if not _picture:
		_write_receipt()
		quit(0)
		return
	_stage(node)


func _scene(folder: String) -> void:
	_node = SceneImporter.import_scene(folder)
	if not _node:
		quit(1)
		return
	root.add_child(_node)
	var placed := []
	var resources := {}
	var skeletons := {}
	for key in _node.get_meta("greenware_order"):
		var item := _node.get_node(NodePath(key)) as Node3D
		var meta: Dictionary = item.get_meta("greenware_placement")
		var xf := _global(item)
		var b := xf.basis
		var pos := xf.origin
		var world := [[b.x.x, b.y.x, b.z.x, pos.x], [b.x.y, b.y.y, b.z.y, pos.y],
			[b.x.z, b.y.z, b.z.z, pos.z], [0, 0, 0, 1]]
		var count := 0
		var meshes := []
		var geometry := []
		var rigs := []
		var slots := {}
		for mi in _meshes(_tree(item)):
			var entry: Dictionary = mi.get_meta("greenware_mesh")
			if not resources.has(mi.mesh):
				resources[mi.mesh] = resources.size()
			meshes.append(entry.mesh)
			geometry.append(resources[mi.mesh])
			if mi.skin:
				var skeleton: Skeleton3D = mi.get_node(mi.skeleton)
				if not skeletons.has(skeleton):
					skeletons[skeleton] = skeletons.size()
				var rig: int = skeletons[skeleton]
				if not rigs.has(rig):
					rigs.append(rig)
				if mi.has_meta("greenware_swap_slot"):
					slots[mi.get_meta("greenware_swap_slot")] = {"node": entry.node, "mesh": entry.mesh, "rig": rig}
			for s in mi.mesh.get_surface_count():
				var arrays: Array = mi.mesh.surface_get_arrays(s)
				var indices = arrays[Mesh.ARRAY_INDEX]
				count += int((indices.size() if indices != null else arrays[Mesh.ARRAY_VERTEX].size()) / 3.0)
		placed.append({"name": String(item.name), "node": meta.node, "world": world, "meshes": meshes,
			"triangles": count, "geometry": geometry, "rigs": rigs, "slots": slots})
	var box := _box(_meshes(_tree(_node)))
	var info := Engine.get_version_info()
	_receipt = {"receipt": "receipt-1", "engine": "godot", "engine_version": info.string,
		"importer": GreenwareBundle.IMPORTER, "asset": String(_node.name), "placements": placed,
		"materials": {}, "bounds": {"min": _vec(box.position), "max": _vec(box.end)},
		"loaded": GreenwareBundle.loaded.duplicate(true), "skipped": [], "picture": "", "renderer": ""}
	if not _picture:
		_write_receipt()
		quit(0)
		return
	_stage(_node)


func _vec(v: Vector3) -> Array:
	return [v.x, v.y, v.z]


## A node's place in the world, composed from Godot's own local transforms up its parents. The receipt runs
## in _initialize, before the scene is inside the tree, where global_transform is not yet kept.
func _global(n: Node) -> Transform3D:
	var xf: Transform3D = n.transform
	var p := n.get_parent()
	while p is Node3D:
		xf = p.transform * xf
		p = p.get_parent()
	return xf


## A level's top node and every node under it: its moving parts' nodes.
func _tree(top: Node) -> Array:
	var out := [top]
	for child in top.get_children():
		out += _tree(child)
	return out


func _meshes(nodes: Array) -> Array:
	return nodes.filter(func(n): return n is MeshInstance3D)


## Bounds from the vertices in their places: a turned node's own box would overshoot.
func _box(meshes: Array) -> AABB:
	var box := AABB()
	var first := true
	for mi in meshes:
		var xf: Transform3D = _global(mi)
		for s in mi.mesh.get_surface_count():
			for v in mi.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]:
				var p: Vector3 = xf * v
				box = AABB(p, Vector3.ZERO) if first else box.expand(p)
				first = false
	return box


func _read_back(node: Node3D) -> Dictionary:
	var levels := []
	var objects := []
	var level0 := AABB()
	for top in node.get_children():
		if not top.has_meta("greenware_level"):
			continue
		var level: int = top.get_meta("greenware_level")
		var level_triangles := 0
		var level_materials := []
		for mi in _meshes(_tree(top)):
			var mesh: Mesh = mi.mesh
			var triangles := 0
			var materials := []
			var uv_sets := []
			for s in mesh.get_surface_count():
				var arrays := mesh.surface_get_arrays(s)
				var idx = arrays[Mesh.ARRAY_INDEX]
				triangles += (idx.size() if idx != null else arrays[Mesh.ARRAY_VERTEX].size()) / 3
				var mat := mesh.surface_get_material(s)
				materials.append(_slot_name(mi, s, mat))
				if arrays[Mesh.ARRAY_TEX_UV] != null and not uv_sets.has("UV"):
					uv_sets.append("UV")
				if arrays[Mesh.ARRAY_TEX_UV2] != null and not uv_sets.has("UV2"):
					uv_sets.append("UV2")
				for c in 4:
					if arrays[Mesh.ARRAY_CUSTOM0 + c] != null and not uv_sets.has("CUSTOM%d" % c):
						uv_sets.append("CUSTOM%d" % c)
			var box := _box([mi])
			objects.append({"name": String(mi.name), "type": "mesh", "level": level, "triangles": triangles,
				"bounds": {"min": _vec(box.position), "max": _vec(box.end)}, "materials": materials,
				"uv_sets": uv_sets})
			level_triangles += triangles
			for m in materials:
				if not level_materials.has(m):
					level_materials.append(m)
		var entry := {"level": level, "triangles": level_triangles, "materials": level_materials}
		if level > 0:  # level 0's corners are the receipt's own `corners`
			var far := _corners_of(_meshes(_tree(top)))
			far["level"] = level
			entry["corners"] = far
		levels.append(entry)
		if level == 0:
			level0 = _box(_meshes(_tree(top)))
	var part_names := {}
	for part in node.get_meta("greenware_sidecar").get("parts", []):
		part_names[str(int(part["id"]))] = part["group"]
	var info := Engine.get_version_info()
	return {
		"receipt": "receipt-1", "engine": "godot", "engine_version": "%s.%s.%s %s" % [info.major, info.minor, info.patch, info.status],
		"importer": GreenwareBundle.IMPORTER, "asset": String(node.name), "levels": levels, "objects": objects,
		"bounds": {"min": _vec(level0.position), "max": _vec(level0.end)},
		"picture": "", "renderer": "", "skipped": [], "part_names": part_names,
	}


## Level 0's triangles as Godot holds them, corner by corner. glTF's TEXCOORD_1 arrives in UV2;
## TEXCOORD_2 and TEXCOORD_3 arrive packed in CUSTOM0: RG float for set 2 alone, RGBA float (set 2's x, y,
## then set 3's x, y) for both.
func _damage(node: Node3D) -> Array:
	var seen := []
	for level in _level_count(node):
		var visible_pieces := []
		for mi in _meshes(_tree(_level_top(node, level))):
			if mi.visible and mi.has_meta("greenware_damage"):
				visible_pieces.append(mi.get_meta("greenware_damage"))
		if level and seen != visible_pieces:
			return ["inconsistent levels"]
		seen = visible_pieces
	return seen


func _level0(node: Node3D) -> Node3D:
	for top in node.get_children():
		if top.get_meta("greenware_level", -1) == 0:
			return top
	return null


func _level_count(node: Node3D) -> int:
	return node.get_children().filter(func(c): return c.has_meta("greenware_level")).size()


func _level_top(node: Node3D, level: int) -> Node3D:
	for top in node.get_children():
		if top.get_meta("greenware_level", -1) == level:
			return top
	return null


## Each hand-over as the meshes hold it: where level k's meshes start showing, which must be where every mesh
## of level k-1 stops. A level whose meshes disagree, or do not meet the level before, reports -1.
func _switch(node: Node3D, last: int) -> Dictionary:
	var values := []
	var bias := []
	for k in range(1, last + 1):
		var begins := {}
		for mi in _meshes(_tree(_level_top(node, k))):
			begins[mi.visibility_range_begin] = true
			if not bias.has(mi.lod_bias):
				bias.append(mi.lod_bias)
		var ends := {}
		for mi in _meshes(_tree(_level_top(node, k - 1))):
			ends[mi.visibility_range_end] = true
		var one: bool = begins.size() == 1 and ends.size() == 1 and begins.keys()[0] == ends.keys()[0]
		values.append(begins.keys()[0] if one else -1.0)
	return {"view": GreenwareBundle.VIEW, "unit": "distance_m", "values": values,
		"lod_bias": bias[0] if bias.size() == 1 else bias}


func _corners(node: Node3D) -> Dictionary:
	return _corners_of(_meshes(_tree(_level0(node))))


func _corners_of(meshes: Array) -> Dictionary:
	var pos := []
	var nrm := []
	var color := []
	var has_colors := false
	var material := []  # each triangle's material, as the instance draws its surface
	var ignored := []  # materials drawn without their surface's vertex colours
	var uv := {"0": [], "1": [], "2": [], "3": [], "4": []}
	for mi in meshes:
		var xf: Transform3D = _global(mi)
		var mesh: Mesh = mi.mesh
		for s in mesh.get_surface_count():
			var mat: Material = mi.get_active_material(s)
			var mat_name := _slot_name(mi, s, mat)
			var a := mesh.surface_get_arrays(s)
			var verts: PackedVector3Array = a[Mesh.ARRAY_VERTEX]
			var normals: PackedVector3Array = a[Mesh.ARRAY_NORMAL]
			var colors = a[Mesh.ARRAY_COLOR]
			# glTF multiplies the base colour by COLOR_0; a material that leaves it out draws without the paint.
			if colors != null and mat is BaseMaterial3D and not mat.vertex_color_use_as_albedo \
					and not ignored.has(mat_name):
				ignored.append(mat_name)
			if colors != null and not has_colors:
				has_colors = true
				color.resize(pos.size())
				color.fill([1.0, 1.0, 1.0, 1.0])
			var uv0 = a[Mesh.ARRAY_TEX_UV]
			var uv1 = a[Mesh.ARRAY_TEX_UV2]
			var custom = a[Mesh.ARRAY_CUSTOM0]
			var slide = a[Mesh.ARRAY_CUSTOM1]
			var slide_stride: int = slide.size() / verts.size() if slide != null and verts.size() > 0 else 0
			# Godot packs set 2 alone as RG (two floats a vertex), and sets 2 and 3 together as RGBA (four).
			var stride: int = custom.size() / verts.size() if custom != null and verts.size() > 0 else 0
			var idx = a[Mesh.ARRAY_INDEX]
			var count: int = idx.size() if idx != null else verts.size()
			for t in count / 3:
				material.append(mat_name)
			for c in count:
				var v: int = idx[c] if idx != null else c
				pos.append(_vec(xf * verts[v]))
				nrm.append(_vec((xf.basis * normals[v]).normalized()))
				if has_colors:
					var rgba: Color = colors[v] if colors != null else Color.WHITE
					color.append([rgba.r, rgba.g, rgba.b, rgba.a])
				if uv0 != null:
					uv["0"].append([uv0[v].x, uv0[v].y])
				if uv1 != null:
					uv["1"].append([uv1[v].x, uv1[v].y])
				if custom != null:
					uv["2"].append([custom[stride * v], custom[stride * v + 1]])
					if stride == 4:
						uv["3"].append([custom[stride * v + 2], custom[stride * v + 3]])
				if slide_stride >= 2:
					uv["4"].append([slide[slide_stride * v], slide[slide_stride * v + 1]])
	for k in uv.keys():
		if uv[k].is_empty():
			uv.erase(k)
	var result := {"level": 0, "position": pos, "normal": nrm, "uv": uv, "material": material}
	if has_colors:
		result["color"] = color
		result["colours_ignored_by"] = ignored
	return result


## The importer's stored joint, moved `at` (metres or degrees) in the node's own frame.
func _motion(j: Dictionary, at: float) -> Transform3D:
	var a: Array = j["axis"]
	var axis := Vector3(a[0], a[1], a[2]).normalized()
	if j["kind"] == "slide":
		return Transform3D(Basis(), axis * at)
	return Transform3D(Basis(axis, deg_to_rad(at)), Vector3.ZERO)


## Each attachment point's marker: the node it rides in, its place and its own axes, in the world.
func _sockets(node: Node3D) -> Array:
	var out := []
	var found := _tree(_level0(node)).filter(func(n): return n.has_meta("greenware_attachment"))
	found.sort_custom(func(a, b): return String(a.name) < String(b.name))
	for n in found:
		var xf: Transform3D = _global(n)
		var parent: Node = n.get_parent()
		var parent_name := String(parent.bone_name) if parent is BoneAttachment3D else String(parent.name)
		out.append({"name": String(n.name), "type": n.get_class(), "parent": parent_name, "position": _vec(xf.origin),
			"axes": [_vec(xf.basis.x.normalized()), _vec(xf.basis.y.normalized()), _vec(xf.basis.z.normalized())]})
	return out


## Each moving part's node: its parent, pivot and stored limits, and its corners and those of the nodes on it,
## moved by Godot to each limit.
func _joints(node: Node3D) -> Array:
	var out := []
	for n in _tree(_level0(node)):
		if not n.has_meta("greenware_joint"):
			continue
		var j: Dictionary = n.get_meta("greenware_joint")
		var rest: Transform3D = n.transform
		var moved := []
		for at in j["limits"]:
			n.transform = rest * _motion(j, at)
			moved.append({"at": at, "corners": _corners_of(_meshes(_tree(n))), "sockets": _sockets(node),
				"collision": _collision(node).filter(func(s): return s.has("node"))})
		n.transform = rest
		out.append({"node": String(n.name), "parent": String(n.get_parent().name), "kind": j["kind"],
			"limits": j["limits"], "pivot": _vec(_global(n).origin), "moved": moved})
	return out


## Each collision shape as Godot holds it, in the world: a box's eight corners, a capsule's two sphere centres
## and radius, a hull's corners.
func _collision(node: Node3D) -> Array:
	var out := []
	var body := node.get_node_or_null("collision")
	if body == null:
		return out
	for cs in node.find_children("*", "CollisionShape3D", true, false):
		var xf: Transform3D = _global(cs)
		var sh: Shape3D = cs.shape
		var entry := {"group": String(cs.name), "name": String(cs.name), "type": sh.get_class(), "surface": cs.get_meta("greenware_surface", "")}
		var binding: Node = cs.get_parent().get_parent()
		if binding is BoneAttachment3D:
			entry["bone"] = String(binding.bone_name)
		elif binding != null and binding.has_meta("greenware_joint"):
			entry["node"] = String(binding.name)
		var box := AABB()
		if sh is BoxShape3D:
			var h: Vector3 = sh.size / 2.0
			var corners := []
			for sx in [-1.0, 1.0]:
				for sy in [-1.0, 1.0]:
					for sz in [-1.0, 1.0]:
						corners.append(_vec(xf * Vector3(sx * h.x, sy * h.y, sz * h.z)))
			entry["shape"] = "box"
			entry["corners"] = corners
			box = xf * AABB(-h, sh.size)
		elif sh is CapsuleShape3D:
			var half: float = sh.height / 2.0 - sh.radius
			entry["shape"] = "capsule"
			entry["ends"] = [_vec(xf * Vector3(0, -half, 0)), _vec(xf * Vector3(0, half, 0))]
			entry["radius"] = sh.radius * xf.basis.get_scale().x
			# A capsule's box is its two sphere centres grown by its radius.
			box = AABB(xf * Vector3(0, -half, 0), Vector3.ZERO).expand(xf * Vector3(0, half, 0)).grow(entry["radius"])
		elif sh is ConvexPolygonShape3D:
			var points := []
			for p in sh.points:
				points.append(_vec(xf * p))
			entry["shape"] = "hull"
			entry["points"] = points
			box = AABB(xf * sh.points[0], Vector3.ZERO)
			for p in sh.points:
				box = box.expand(xf * p)
		entry["bounds"] = {"min": _vec(box.position), "max": _vec(box.end)}
		out.append(entry)
	return out


## The nearest node above `n` that a thing rides on: a bone (by its BoneAttachment3D), a moving part's node, or
## the asset's own node.
func _rides_on(n: Node, node: Node3D) -> String:
	var p := n.get_parent()
	while p != null and p != node:
		if p is BoneAttachment3D:
			return String(p.bone_name)
		if p.has_meta("greenware_joint"):
			return String(p.name)
		p = p.get_parent()
	return String(node.name)


## The names Godot holds after the import, from its own nodes and materials (M2-08): the asset's node and each
## moving part's, each with its parent; the material on each mesh surface, over every level (a project's own
## material is named by its slot, as elsewhere in the receipt); each attachment point and each collision shape,
## with what it rides on.
func _names(node: Node3D) -> Dictionary:
	var nodes := [{"name": String(node.name), "parent": null}]
	var attachments := []
	for n in _tree(_level0(node)):
		if n.has_meta("greenware_joint"):
			nodes.append({"name": String(n.name), "parent": String(n.get_parent().name)})
		if n.has_meta("greenware_attachment"):
			var parent: Node = n.get_parent()
			attachments.append({"name": String(n.name),
				"parent": String(parent.bone_name) if parent is BoneAttachment3D else String(parent.name)})
	var slots := []
	for top in node.get_children():
		if not top.has_meta("greenware_level"):
			continue
		for mi in _meshes(_tree(top)):
			for s in mi.mesh.get_surface_count():
				var mat: Material = mi.get_active_material(s)
				var slot_name := _surface_name(mi, s, mat)
				if mat != null and not slots.has(slot_name):
					slots.append(slot_name)
	var colliders := []
	for cs in node.find_children("*", "CollisionShape3D", true, false):
		colliders.append({"name": String(cs.name), "parent": _rides_on(cs, node)})
	return {"nodes": nodes, "slots": slots, "attachments": attachments, "colliders": colliders}


## The gameplay data Godot keeps: all of it as data on the asset's node. The project's own data is carried, not
## read, so each namespace is reported as skipped.
func _gameplay(node: Node3D) -> Dictionary:
	var g: Dictionary = node.get_meta("greenware_gameplay", {})
	var out := {"kept": {}}
	for key in ["surface", "mass_kg", "project"]:
		if g.has(key):
			out[key] = g[key]
			out["kept"][key] = "data"
	if node.get_node_or_null("collision") != null:
		out["kept"]["collision"] = "native"
	return out


## The materials of level 0 that draw both faces.
func _two_sided(node: Node3D) -> Array:
	var names := []
	for top in node.get_children():
		if not top.has_meta("greenware_level"):
			continue
		for mi in _meshes(_tree(top)):
			var mesh: Mesh = mi.mesh
			for s in mesh.get_surface_count():
				var mat := mesh.surface_get_material(s)
				if mat is BaseMaterial3D and mat.cull_mode == BaseMaterial3D.CULL_DISABLED and not names.has(_slot_name(mi, s, mat)):
					names.append(_slot_name(mi, s, mat))
	names.sort()
	return names


## Each material's settings as its BaseMaterial3D holds them, over every level (M1-04).
func _materials(node: Node3D) -> Dictionary:
	var out := {}
	for top in node.get_children():
		if not top.has_meta("greenware_level"):
			continue
		for mi in _meshes(_tree(top)):
			var mesh: Mesh = mi.mesh
			for s in mesh.get_surface_count():
				var mat := mesh.surface_get_material(s)
				if mat != null and not out.has(_slot_name(mi, s, mat)):
					out[_slot_name(mi, s, mat)] = _material_settings(mat)
	return out


## Whether a surface draws with a material of the project's own (M1-12).
func _project(mi: MeshInstance3D, s: int, mat: Material) -> bool:
	return mat != null and mat != mi.mesh.get_meta("greenware_slots")[s]["plain"]


## The slot's name as Godot holds it (M2-08): the mesh surface's own name, which Godot's glTF import gives each
## surface from its material; where a surface has none, the name the rest of the receipt uses (_slot_name).
func _surface_name(mi: MeshInstance3D, s: int, mat: Material) -> String:
	if mi.mesh is ArrayMesh and String(mi.mesh.surface_get_name(s)) != "":
		return String(mi.mesh.surface_get_name(s))
	return _slot_name(mi, s, mat)


## A material's name, or its slot's where the project's own is bound there.
func _slot_name(mi: MeshInstance3D, s: int, mat: Material) -> String:
	if _project(mi, s, mat):
		return mi.mesh.get_meta("greenware_slots")[s]["slot"]
	return mat.resource_name if mat else ""


## What each slot draws with, over every level: the path of the project's own material, or the GLB's plain one.
func _bound(node: Node3D) -> Dictionary:
	var out := {}
	for top in node.get_children():
		if not top.has_meta("greenware_level"):
			continue
		for mi in _meshes(_tree(top)):
			for s in mi.mesh.get_surface_count():
				var mat: Material = mi.get_active_material(s)
				var drawn := {"id": null, "from": "none"}
				if mat != null:  # by its file, or, for one inside a scene, its name and Godot's id for it in this run
					var id := mat.resource_path if mat.resource_path != "" else "%s #%d" % [mat.resource_name, mat.get_instance_id()]
					drawn = {"id": id, "from": "project" if _project(mi, s, mat) else "greenware"}
				var slot: String = mi.mesh.get_meta("greenware_slots")[s]["slot"]
				if not out.has(slot):
					out[slot] = []
				if not out[slot].has(drawn):
					out[slot].append(drawn)
	return out


func _material_settings(mat: Material) -> Dictionary:
	if not mat is BaseMaterial3D:
		var why := "the material is a %s, not a BaseMaterial3D" % mat.get_class()
		var nr := {}
		for f in ["metallic", "roughness", "alpha_mode", "alpha_cutoff", "base_map", "mr_map", "base_color",
				"normal_map", "normal_scale", "occlusion_map", "occlusion_strength"]:
			nr[f] = why
		return {"not_read": nr}
	var m: BaseMaterial3D = mat
	var out := {"metallic": m.metallic, "roughness": m.roughness}
	if m.emission_enabled:
		var light := m.emission.srgb_to_linear()
		out["glow"] = [light.r, light.g, light.b]
		out["glow_strength"] = m.emission_energy_multiplier
	# Godot's glTF import keeps albedo_color in sRGB: turned back to linear here. Alpha is not encoded.
	var c := m.albedo_color.srgb_to_linear()
	out["base_color"] = [c.r, c.g, c.b, m.albedo_color.a]
	# transparency: scissor is a cut-out; alpha, with or without its depth pre-pass, blends; hash is neither.
	match m.transparency:
		BaseMaterial3D.TRANSPARENCY_DISABLED:
			out["alpha_mode"] = "OPAQUE"
		BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR:
			out["alpha_mode"] = "MASK"
			out["alpha_cutoff"] = m.alpha_scissor_threshold
		BaseMaterial3D.TRANSPARENCY_ALPHA, BaseMaterial3D.TRANSPARENCY_ALPHA_DEPTH_PRE_PASS:
			out["alpha_mode"] = "BLEND"
		_:
			out["alpha_mode"] = "transparency %d" % m.transparency
	var albedo: Texture2D = m.albedo_texture
	out["base_map"] = albedo != null
	if albedo != null:
		out["base_map_size"] = [albedo.get_width(), albedo.get_height()]
		if albedo is ImageTexture:
			out["base_map_mipmaps"] = albedo.get_image().get_mipmap_count()
	# glTF's metal-and-roughness picture: bound when metal reads its blue and roughness its green.
	var metal: Texture2D = m.metallic_texture
	var rough: Texture2D = m.roughness_texture
	out["mr_map"] = (metal != null and rough != null
		and m.metallic_texture_channel == BaseMaterial3D.TEXTURE_CHANNEL_BLUE
		and m.roughness_texture_channel == BaseMaterial3D.TEXTURE_CHANNEL_GREEN)
	if out["mr_map"]:
		out["mr_map_size"] = [metal.get_width(), metal.get_height()]
		if metal is ImageTexture:
			out["mr_map_mipmaps"] = metal.get_image().get_mipmap_count()
	if m.normal_texture != null:
		out["normal_map"] = m.normal_enabled
		out["normal_map_size"] = [m.normal_texture.get_width(), m.normal_texture.get_height()]
		out["normal_scale"] = m.normal_scale
	if m.ao_texture != null:
		out["occlusion_map"] = m.ao_enabled and m.ao_texture_channel == BaseMaterial3D.TEXTURE_CHANNEL_RED
		out["occlusion_map_size"] = [m.ao_texture.get_width(), m.ao_texture.get_height()]
		out["not_read"] = {"occlusion_strength": "BaseMaterial3D has no separate indirect occlusion strength"}
	return out


func _write_receipt() -> void:
	var f := FileAccess.open(_out.path_join("receipt.json"), FileAccess.WRITE)
	f.store_string(JSON.stringify(_receipt, "  ", true, true))
	f.close()


func _stage(node: Node3D) -> void:
	var box: AABB = _receipt_aabb()
	var centre := box.get_center()
	var radius := maxf(0.05, box.size.length() / 2.0)
	# front-right and above: in glTF's frame the front is +Z and the right is -X
	var dir := Vector3(-0.55, 0.6, 1.0).normalized()
	var cam := Camera3D.new()
	cam.fov = 39.6
	root.add_child(cam)
	cam.look_at_from_position(centre + dir * radius * 3.2, centre, Vector3.UP)
	cam.current = true
	var sun := DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-50, -35, 0)
	sun.light_energy = 1.2
	root.add_child(sun)
	_sun = sun
	var env := WorldEnvironment.new()
	env.environment = Environment.new()
	env.environment.background_mode = Environment.BG_COLOR
	env.environment.background_color = Color(0.35, 0.38, 0.42)
	env.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.environment.ambient_light_color = Color(0.3, 0.31, 0.33)
	_env = env.environment
	root.add_child(env)


func _receipt_aabb() -> AABB:
	var b: Dictionary = _receipt["bounds"]
	var lo := Vector3(b["min"][0], b["min"][1], b["min"][2])
	var hi := Vector3(b["max"][0], b["max"][1], b["max"][2])
	return AABB(lo, hi - lo)


func _process(_delta: float) -> bool:
	if not _picture:
		return false
	_frames += 1
	if _frames == 8:
		var img := root.get_texture().get_image()
		if img.save_png(_out.path_join("picture.png")) != OK:
			quit(1)
			return false
		if not _sheet_begin():
			_picture_done()
	elif _frames > 8 and _sheet_at >= 0:
		_sheet_step()
	elif _frames > 8 and _step > -2:
		_skin_step()
	return false


func _picture_done() -> void:
	var f := FileAccess.open(_out.path_join("picture.json"), FileAccess.WRITE)
	f.store_string(JSON.stringify({"capture_id": _out.get_file(), "sheet_views": _sheet_done, "sheet_light": _sheet_light,
		"far_pictures": _far_done,
		"renderer": RenderingServer.get_current_rendering_driver_name() + " " + RenderingServer.get_video_adapter_name()}))
	f.close()
	if not _skin_begin():
		quit(0)


func _v(a: Array) -> Vector3:
	return Vector3(a[0], a[1], a[2])


## The review sheet's side views, with the sheet's camera and sun as Greenware gives them in Godot's frame
## (sheet-views.json, M2-08): orthographic, level 0 alone, on a clear background (alpha kept).
func _sheet_begin() -> bool:
	var path := _out.path_join("sheet-views.json")
	if not FileAccess.file_exists(path):
		return false
	_sheet = JSON.parse_string(FileAccess.get_file_as_string(path))
	for top in _node.get_children():
		if top.has_meta("greenware_level"):
			var zero: bool = top.get_meta("greenware_level") == _sheet["level"]
			top.visible = zero
			if zero:
				for mi in _meshes(_tree(top)):
					mi.visibility_range_begin = 0.0
					mi.visibility_range_end = 0.0
	var sun := _v(_sheet["sun"])
	var up := Vector3.UP if absf(sun.y) < 0.99 else Vector3.BACK
	_sun.global_transform = Transform3D(Basis.looking_at(-sun, up), Vector3.ZERO)
	_sheet_lights(_sheet.get("light", {}))
	_sheet_port = SubViewport.new()
	_sheet_port.size = Vector2i(int(_sheet["size"]), int(_sheet["size"]))
	_sheet_port.transparent_bg = true
	_sheet_port.msaa_3d = Viewport.MSAA_4X
	_sheet_port.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	root.add_child(_sheet_port)
	_sheet_cam = Camera3D.new()
	_sheet_cam.projection = Camera3D.PROJECTION_ORTHOGONAL
	_sheet_port.add_child(_sheet_cam)
	_sheet_cam.current = true
	_sheet_at = 0
	_sheet_aim()
	return true


func _sheet_aim() -> void:
	var v: Dictionary = _sheet_view()
	_sheet_cam.size = v["height"]
	_sheet_cam.near = maxf(0.0001, v["far"] * 1e-5)
	_sheet_cam.far = v["far"]
	_sheet_cam.look_at_from_position(_v(v["eye"]), _v(v["target"]), _v(v["up"]))
	_sheet_wait = 4


## The view being drawn: one of the sheet's views, then the far view for each far level.
func _sheet_view() -> Dictionary:
	if _far_at < 0:
		return _sheet["views"][_sheet_at]
	for v in _sheet["views"]:
		if v["name"] == _sheet["far"]["view"]:
			return v
	return _sheet["views"][0]


## Show one level alone, every mesh of it whatever its distance.
func _show_level(level: int) -> void:
	for top in _node.get_children():
		if top.has_meta("greenware_level"):
			var shown: bool = int(top.get_meta("greenware_level")) == level
			top.visible = shown
			if shown:
				for mi in _meshes(_tree(top)):
					mi.visibility_range_begin = 0.0
					mi.visibility_range_end = 0.0


func _sheet_step() -> void:
	_sheet_wait -= 1
	if _sheet_wait > 0:
		return
	var file: String
	if _far_at < 0:
		file = String(_sheet["file"]).replace("{}", _sheet_view()["name"])
	else:
		file = String(_sheet["far"]["file"]).replace("{}", str(int(_sheet["far"]["levels"][_far_at])))
	if _sheet_port.get_texture().get_image().save_png(_out.path_join(file)) != OK:
		quit(1)
		return
	if _far_at < 0:
		_sheet_done[_sheet_view()["name"]] = file
		_sheet_at += 1
	else:
		_far_done[str(int(_sheet["far"]["levels"][_far_at]))] = file
		_far_at += 1
	if _far_at < 0 and _sheet_at < _sheet["views"].size():
		_sheet_aim()
		return
	var far: Dictionary = _sheet.get("far", {})
	if _far_at < 0 and not far.is_empty():
		_far_at = 0
	if _far_at >= 0 and _far_at < far.get("levels", []).size():
		_show_level(int(far["levels"][_far_at]))
		_sheet_aim()
		return
	_sheet_at = -1
	_sheet_port.queue_free()
	_picture_done()


## The comparison uses look-1's neutral curve. Godot samples a 3D
## colour adjustment in sRGB at normalized texture coordinates. Keep the
## adjustment on the capture environment only, never on an imported node.
func _neutral_scene_lut(headroom: float) -> ImageTexture3D:
	const N = 32
	var slices: Array[Image] = []
	for b in N:
		var img := Image.create(N, N, false, Image.FORMAT_RGBAH)
		for g in N:
			for r in N:
				var rgb := Color((r + .5)/N, (g + .5)/N, (b + .5)/N).srgb_to_linear()
				var c := Vector3(rgb.r, rgb.g, rgb.b) * headroom
				var low := minf(c.x, minf(c.y, c.z))
				c -= Vector3.ONE * (low - 6.25*low*low if low < .08 else .04)
				var peak := maxf(c.x, maxf(c.y, c.z))
				if peak > .76:
					var shoulder := 1.0 - .0576/(peak - .52)
					c = Vector3.ONE.lerp(c / peak, 1.0/(1.0 + .15*(peak - shoulder))) * shoulder
				img.set_pixel(r, g, Color(c.x, c.y, c.z).linear_to_srgb())
		slices.append(img)
	var cube := ImageTexture3D.new()
	if cube.create(Image.FORMAT_RGBAH, N, N, N, false, slices) != OK:
		return null
	return cube


## look-1's light for the sheet's views, as sheet-views.json gives it. Godot's colours are sRGB-encoded and its light
## energy already carries pi (a matte surface facing a light of energy e returns albedo * e), so the sun's energy is
## the light's sun_lambert. The fallback ambient for older sheets is the sky's horizon term. Only the
## sheet's views are drawn after this.
func _sheet_lights(light: Dictionary) -> void:
	if light.is_empty():
		return
	var c: Array = light["sun_colour"]
	_sun.light_color = Color(c[0], c[1], c[2]).linear_to_srgb()
	_sun.light_energy = light["sun_lambert"]
	_sun.shadow_enabled = true  # the sheet's sun casts shadows
	var h: Array = light["sky"]["horizon"]
	_env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	_env.ambient_light_color = Color(h[0], h[1], h[2]).linear_to_srgb()
	_env.ambient_light_energy = 1.0
	_env.ambient_light_sky_contribution = 0.0
	_env.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	_env.tonemap_exposure = 1.0
	_sheet_light = {"sun": "a DirectionalLight3D of energy sun_lambert, casting shadows",
		"sky": "a flat ambient of the horizon term", "tone": "linear"}
	if light.has("environment"):
		var src: Dictionary = light.environment
		var pixels := Marshalls.base64_to_raw(src.linear_rgba)
		var image := Image.create_from_data(int(src.width), int(src.height), false, Image.FORMAT_RGBA8, pixels)
		# An HDR texture tells Godot the bytes were already in linear light.
		image.convert(Image.FORMAT_RGBF)
		var material := PanoramaSkyMaterial.new()
		material.panorama = ImageTexture.create_from_image(image)
		var sky := Sky.new()
		sky.process_mode = Sky.PROCESS_MODE_QUALITY
		sky.sky_material = material
		_env.sky = sky
		_env.reflected_light_source = Environment.REFLECTION_SOURCE_SKY
		_env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
		_env.ambient_light_energy = src.diffuse
		_env.ambient_light_sky_contribution = 1.0
		_sheet_light.sky = "look-1 sky for ambient light and reflections"
	# Keep two stops of headroom before Godot clamps the adjustment input.
	# Restore that scale in linear light inside the neutral tone curve.
	const HEADROOM := 4.0
	var cube := _neutral_scene_lut(HEADROOM)
	if cube != null:
		_env.tonemap_exposure = 1.0 / HEADROOM
		_env.adjustment_color_correction = cube
		_env.adjustment_enabled = true
		_sheet_light.tone = "look-1 neutral (32 cubed sRGB LUT, input clamped at 4x white)"
		return
	# Linear output clips HDR channels independently and changes their hue.
	# Use a native shoulder on the comparison viewport when a material emits above white.
	for m in _receipt["materials"].values():
		if m.has("glow") and m.glow.max() * m.glow_strength > 1.0:
			_env.tonemap_mode = Environment.TONE_MAPPER_AGX
			_sheet_light.tone = "AgX for HDR emission"
			break


## The skinned level's player, mesh and skeleton; false when the asset has no skeleton.
func _skin_begin() -> bool:
	var sk: Dictionary = _node.get_meta("greenware_sidecar", {}).get("skeleton", {})
	if sk.is_empty():
		return false
	# The last comparison camera forced the most distant level. Restore the
	# full outfit before measuring how its individual controls show and hide.
	_show_level(0)
	var top := _level0(_node)
	var players := top.find_children("*", "AnimationPlayer", true, false)
	var skeletons := top.find_children("*", "Skeleton3D", true, false)
	if players.size() != 1 or skeletons.size() != 1:
		push_error("greenware: the skinned level has %d players and %d skeletons" % [players.size(), skeletons.size()])
		_write_skin()
		return false
	_player = players[0]
	_skeleton = skeletons[0]
	var own := []
	var swaps := []
	for m in _meshes(_tree(top)):
		if m.skin != null:
			_mesh = m
			if m.has_meta("greenware_swap_slot"):
				swaps.append(m)
			else:
				own.append(m)
	swaps.sort_custom(func(a, b): return String(a.get_meta("greenware_swap_slot")) < String(b.get_meta("greenware_swap_slot")))
	_skinned = own + swaps
	var clip: String = sk["clip"]["name"]
	if _mesh == null or not _player.has_animation(clip):
		push_error("greenware: no skinned mesh, or no clip " + clip)
		_write_skin()
		return false
	_skin = {"skinned_by": "engine", "bones": [], "poses": [], "samples": sk["clip"]["samples_s"], "clip": clip}
	for k in range(1, _level_count(_node)):
		var parts := []
		for m in _meshes(_tree(_level_top(_node, k))):
			if m.skin == null or m.get_node_or_null(m.skeleton) != _skeleton:
				push_error("level %d has another skeleton" % k)
				_write_skin()
				return false
			parts.append(m)
		_distant.append(parts)
	_step = -1
	return true


func _skin_verts(mesh: Mesh, mi: MeshInstance3D = null) -> Array:
	var xf: Transform3D = (mi if mi != null else _mesh).global_transform
	var pts := []
	for s in mesh.get_surface_count():
		for v in mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]:
			pts.append(_vec(xf * v))
	return pts


## Each swap slot as Godot holds it (M1-51): its MeshInstance3D, the Skeleton3D it is bound to, its skin's bones in
## binding order and its triangles; and whether setting its `visible` false hides it alone in the tree, and true
## again shows what was shown.
func _swap_slots() -> Array:
	var out := []
	var shown := func(): return _skinned.map(func(m): return m.is_visible_in_tree())
	for mi in _skinned:
		if not mi.has_meta("greenware_swap_slot"):
			continue
		var before: Array = shown.call()
		mi.visible = false
		var hidden: Array = shown.call()
		mi.visible = true
		var after: Array = shown.call()
		var i: int = _skinned.find(mi)
		var hides: bool = not hidden[i]
		for k in _skinned.size():
			if k != i and hidden[k] != before[k]:
				hides = false
		var joints := []
		for b in mi.skin.get_bind_count():
			var bone: StringName = mi.skin.get_bind_name(b)
			joints.append(String(bone) if bone != &"" else _skeleton.get_bone_name(mi.skin.get_bind_bone(b)))
		var tris := 0
		for s in mi.mesh.get_surface_count():
			var idx = mi.mesh.surface_get_arrays(s)[Mesh.ARRAY_INDEX]
			tris += (idx.size() if idx != null else mi.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX].size()) / 3
		var bound: Node = mi.get_node_or_null(mi.skeleton)
		out.append({"name": String(mi.get_meta("greenware_swap_slot")), "object": String(mi.name),
			"skeleton": String(bound.get_path()) if bound != null else "", "joints": joints, "triangles": tris,
			"hides": hides, "shows": after == before and before[i]})
	return out


func _skin_heads() -> Dictionary:
	var heads := {}
	for b in _skeleton.get_bone_count():
		heads[_skeleton.get_bone_name(b)] = _vec((_skeleton.global_transform * _skeleton.get_bone_global_pose(b)).origin)
	return heads


func _baked_positions(parts: Array) -> Array:
	var posed := []
	for mi in parts:
		var baked: ArrayMesh = mi.bake_mesh_from_current_skeleton_pose()
		if baked == null:
			return []
		posed.append_array(_skin_verts(baked, mi))
	return posed


## One frame of the skin's walk: first the rest, then each sample time, sought on one frame and baked on the next.
func _skin_step() -> void:
	var samples: Array = _skin["samples"]
	if _step == -1:
		var rest := []
		var ranges := []
		for mi in _skinned:
			var vertices := _skin_verts(mi.mesh, mi)
			rest.append_array(vertices)
			var slot = String(mi.get_meta("greenware_swap_slot")) if mi.has_meta("greenware_swap_slot") else null
			ranges.append({"slot": slot, "count": vertices.size()})
		_skin["rest"] = {"position": rest}
		var swaps := _swap_slots()
		if not swaps.is_empty():
			_skin["slots"] = swaps
			_skin["vertex_ranges"] = ranges
			_skin["skeleton"] = String(_skeleton.get_path())
		var heads := _skin_heads()
		for b in _skeleton.get_bone_count():
			var up: int = _skeleton.get_bone_parent(b)
			var bone_name := _skeleton.get_bone_name(b)
			var parent: String = _skeleton.get_bone_name(up) if up >= 0 else String(_skeleton.get_parent().name)
			_skin["bones"].append({"name": bone_name, "parent": parent, "head": heads[bone_name]})
		if not _distant.is_empty():
			_skin["skeleton"] = String(_skeleton.get_path())
			_skin["far"] = []
			for i in _distant.size():
				var coords := []
				var spans := []
				for part in _distant[i]:
					var verts := _skin_verts(part.mesh, part)
					coords.append_array(verts)
					var tag = String(part.get_meta("greenware_swap_slot")) if part.has_meta("greenware_swap_slot") else null
					spans.append({"slot": tag, "count": verts.size()})
				_skin["far"].append({"level": i + 1, "skinned_by": "engine", "bones": _skin["bones"],
					"skeleton": _skin["skeleton"], "rest": {"position": coords}, "poses": [], "vertex_ranges": spans})
		_player.play(_skin["clip"])
		_player.pause()
	else:
		var posed := _baked_positions(_skinned)
		var pose := {"at": samples[_step], "position": posed,
			"bones": _skin_heads()}
		var sockets := _sockets(_node)
		var collision := _collision(_node)
		if not sockets.is_empty():
			pose["sockets"] = sockets
		if not collision.is_empty():
			pose["collision"] = collision
		_skin["poses"].append(pose)
		for i in _distant.size():
			_skin["far"][i]["poses"].append({"at": samples[_step], "position": _baked_positions(_distant[i]),
				"bones": pose["bones"]})
	_step += 1
	if _step < samples.size():
		_player.seek(samples[_step], true)
		return
	_write_skin()
	quit(0)


func _write_skin() -> void:
	_skin.erase("samples")
	var f := FileAccess.open(_out.path_join("skin.json"), FileAccess.WRITE)
	f.store_string(JSON.stringify(_skin))
	f.close()
