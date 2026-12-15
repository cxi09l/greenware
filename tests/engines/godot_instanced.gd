extends SceneTree
## tests/engines/test_role_bindings.py, test_godot_instanced: a Greenware asset saved as a scene of its own and placed
## twice in a level. Each phase is a fresh process: place; bind from the level, which is refused; bind in the asset's
## own scene; reopen the level. Then an asset whose meshes were saved to files of their own: placed, and bound, which
## is refused.
const GB := preload("res://addons/greenware/greenware_bundle.gd")
const GR := preload("res://addons/greenware/greenware_roles.gd")


func _map(colour: String) -> void:
	var t := GR.new()
	t.materials["metal"] = load("res://%s.tres" % colour)
	ResourceSaver.save(t, GB.ROLES)
	t.take_over_path(GB.ROLES)


## What metal's slot, base, draws with in each placed asset, over its levels.
func _drawn(scene: Node) -> Array:
	var out := []
	for n in [scene] + scene.find_children("*", "Node3D", true, false):
		if not n.has_meta("greenware_sidecar"):
			continue
		var seen := {}  # over every level
		for mi in GB._slot_meshes(n):
			var slots: Array = mi.mesh.get_meta("greenware_slots")
			for s in slots.size():
				if slots[s]["slot"] == "base":
					var m: Material = mi.get_active_material(s)
					seen[m.resource_name if m != null else "nothing"] = true
		var names := seen.keys()
		names.sort()
		out.append(",".join(names))
	return out


func _open(path: String) -> Node:
	var scene := (load(path) as PackedScene).instantiate(PackedScene.GEN_EDIT_STATE_MAIN)
	root.add_child(scene)
	return scene


func _save(scene: Node, path: String) -> void:
	var packed := PackedScene.new()
	packed.pack(scene)
	ResourceSaver.save(packed, path)


func _bind(scene: Node) -> void:  # as the plugin's menu command
	for n in [scene] + scene.find_children("*", "Node3D", true, false):
		if n.has_meta("greenware_sidecar"):
			GB.bind_roles(n)


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var out := {}
	if args[0] == "place":
		for colour in ["red", "blue"]:
			var m := StandardMaterial3D.new()
			m.resource_name = colour
			ResourceSaver.save(m, "res://%s.tres" % colour)
		_map("red")
		var kit := GB.import_bundle(args[1])
		root.add_child(kit)
		_save(kit, "res://asset.tscn")
		var level := Node3D.new()
		level.name = "Level"
		for i in 2:
			var placed := (load("res://asset.tscn") as PackedScene).instantiate(PackedScene.GEN_EDIT_STATE_INSTANCE)
			placed.name = "kit%d" % i
			level.add_child(placed)
			placed.owner = level
		root.add_child(level)
		_save(level, "res://level.tscn")
		out["placed"] = _drawn(level)
	elif args[0] == "from_level":
		var level := _open("res://level.tscn")
		_map("blue")
		_bind(level)
		out["from_level"] = _drawn(level)
		_save(level, "res://level.tscn")
	elif args[0] == "in_asset":
		var asset := _open("res://asset.tscn")
		_bind(asset)
		out["in_asset"] = _drawn(asset)
		_save(asset, "res://asset.tscn")
	elif args[0] == "split_place":
		var kit := GB.import_bundle(args[1])
		root.add_child(kit)
		var meshes := GB._slot_meshes(kit)
		for i in meshes.size():
			ResourceSaver.save(meshes[i].mesh, "res://mesh_%d.res" % i)
			meshes[i].mesh.take_over_path("res://mesh_%d.res" % i)
		_save(kit, "res://split.tscn")
	elif args[0] == "split_bind":
		var kit := _open("res://split.tscn")
		_map("red")
		_bind(kit)
		out["split_bind"] = _drawn(kit)
	else:
		out["reopened"] = _drawn(_open("res://level.tscn"))
	var f := FileAccess.open(args[2], FileAccess.WRITE)
	f.store_string(JSON.stringify(out))
	f.close()
	quit(0)
