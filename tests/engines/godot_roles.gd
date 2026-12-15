extends SceneTree
## The role-binding steps in Godot (M1-12), for tests/engines/test_role_bindings.py.
##   godot --headless --path <project> --script res://godot_roles.gd -- <phase> <args.json> <out.json>
## place  - the steps of three_roles.mjs, then the scene saved as res://placed.tscn.
## reopen - a fresh process, after a material's file was deleted: the scene opened, then bound again.
## map_<material> - the list, with metal mapped to that material.
## after_menu - the scene as the editor's menu command bound and saved it.

const GreenwareBundle = preload("res://addons/greenware/greenware_bundle.gd")
const GreenwareRoles = preload("res://addons/greenware/greenware_roles.gd")

var _mine := {}
var _steps := {}


func _meshes(node: Node) -> Array:
	return node.find_children("*", "MeshInstance3D", true, false)


func _drawn(asset: Node3D) -> Array:
	var out := []
	for top in asset.get_children():
		if not top.has_meta("greenware_level"):
			continue
		var level := {}
		for mi in _meshes(top) + ([top] if top is MeshInstance3D else []):
			for s in mi.mesh.get_surface_count():
				var mat: Material = mi.get_active_material(s)
				var slot: Dictionary = mi.mesh.get_meta("greenware_slots")[s]
				level[slot["slot"]] = null if mat == slot["plain"] else mat.resource_name if mat != null else "nothing"
		out.append(level)
	return out


func _keep(step: String, placed: Array) -> void:
	_steps[step] = {}
	for asset in placed:
		_steps[step][String(asset.name)] = {"levels": _drawn(asset), "unmapped": asset.get_meta("greenware_unmapped")}


func _choose(asset: Node3D, name: String, mat: Material) -> void:
	for mi in _meshes(asset):
		for s in mi.mesh.get_surface_count():
			if mi.mesh.get_meta("greenware_slots")[s]["slot"] == name:
				mi.set_surface_override_material(s, mat)
				return


func _map(changes := {}) -> void:
	var table := GreenwareRoles.new()
	for name in _mine:
		if not name.begins_with("other"):
			table.materials[name] = changes.get(name, _mine[name])
	assert(ResourceSaver.save(table, GreenwareBundle.ROLES) == OK)
	table.take_over_path(GreenwareBundle.ROLES)  # as an edit in the editor is seen at once


func _initialize() -> void:
	var cmd := OS.get_cmdline_user_args()
	var args: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(cmd[1]))
	if cmd[0] == "place":
		_place(args)
	elif cmd[0].begins_with("map_"):
		for name in args["materials"]:
			_mine[name] = load("res://materials/%s_%d.tres" % [name, _mine.size()])
		_map({"metal": _mine[cmd[0].trim_prefix("map_")]})
	elif cmd[0] == "after_menu":
		var holder: Node = (load("res://placed.tscn") as PackedScene).instantiate()
		root.add_child(holder)
		_keep("after_menu", holder.get_children())
	else:
		_reopen()
	var f := FileAccess.open(cmd[2], FileAccess.WRITE)
	f.store_string(JSON.stringify(_steps))
	f.close()
	quit(0)


func _place(args: Dictionary) -> void:
	_steps["names"] = args["roles"].map(func(r): return [GreenwareBundle.role_material_name(r, false), GreenwareBundle.role_material_name(r, true)])
	var b: Dictionary = args["bundles"]
	DirAccess.make_dir_absolute("res://materials")
	for name in args["materials"]:
		var mat := StandardMaterial3D.new()
		var rgb: Array = args["materials"][name]
		mat.albedo_color = Color(rgb[0], rgb[1], rgb[2]).linear_to_srgb()
		mat.resource_name = name
		var file := "res://materials/%s_%d.tres" % [name, _mine.size()]  # Windows cannot hold leaf.tres and Leaf.tres
		assert(ResourceSaver.save(mat, file) == OK)
		_mine[name] = load(file)
	var holder := Node3D.new()
	holder.name = "Placed"
	root.add_child(holder)

	var kit := GreenwareBundle.import_bundle(b["kit"])
	_keep("nothing_mapped", [kit])
	_map()
	GreenwareBundle.bind_roles(kit)
	_keep("mapped_after", [kit])
	var set_on_mesh := GreenwareBundle.import_bundle(b["kit"])  # a choice made on the mesh itself, not as an override
	for mi in _meshes(set_on_mesh):
		for s in mi.mesh.get_surface_count():
			if mi.mesh.get_meta("greenware_slots")[s]["slot"] == "post":
				mi.mesh.surface_set_material(s, _mine["other"])
	GreenwareBundle.bind_roles(set_on_mesh)
	_steps["on_the_mesh"] = _drawn(set_on_mesh).map(func(level): return level["post"])
	set_on_mesh.free()
	var others := [GreenwareBundle.import_bundle(b["cousin"]), GreenwareBundle.import_bundle(b["upper"])]
	_keep("shared", [kit] + others)

	_choose(kit, "post", _mine["other"])  # the project's own choice on this one placed asset
	GreenwareBundle.bind_roles(kit)
	_keep("chosen", [kit])
	var again := GreenwareBundle.import_bundle(b["kit"], kit)
	kit.free()
	kit = again
	_keep("imported_again", [kit])

	_map({"metal": _mine["other_metal"]})
	for asset in [kit] + others:
		GreenwareBundle.bind_roles(asset)
	_keep("changed", [kit] + others)
	_map({"metal": null})
	for asset in [kit] + others:
		GreenwareBundle.bind_roles(asset)
	_keep("gone", [kit] + others)
	_map()
	_choose(kit, "post", null)  # the choice undone
	GreenwareBundle.bind_roles(kit)
	_keep("choice_cleared", [kit])
	var figure := GreenwareBundle.import_bundle(b["figure"])
	for mi in _meshes(figure):
		assert(mi.skin != null)
	_keep("skinned", [figure])

	_choose(kit, "post", _mine["other"])
	for asset in [kit] + others:
		GreenwareBundle.bind_roles(asset)
		holder.add_child(asset)
		GreenwareBundle._own(asset, holder)
	_keep("saved", [kit] + others)
	var scene := PackedScene.new()
	assert(scene.pack(holder) == OK)
	assert(ResourceSaver.save(scene, "res://placed.tscn") == OK)


func _reopen() -> void:
	ResourceLoader.set_abort_on_missing_resources(false)  # as the editor's Open Anyway
	var holder: Node = (load("res://placed.tscn") as PackedScene).instantiate()
	root.add_child(holder)
	_keep("reopened", holder.get_children())
	for asset in holder.get_children():
		GreenwareBundle.bind_roles(asset)
	_keep("bound_again", holder.get_children())
