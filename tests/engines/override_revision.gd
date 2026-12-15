extends SceneTree
const Bundle = preload("res://addons/greenware/greenware_bundle.gd")
const PATH = "res://stand.tscn"


func _sign(asset: Node3D, level: int) -> Array:
	for child in asset.get_children():
		if child.get_meta("greenware_level", -1) != level:
			continue
		var meshes := child.find_children("*", "MeshInstance3D", true, false)
		if child is MeshInstance3D:
			meshes.append(child)
		for mi in meshes:
			var slots: Array = mi.mesh.get_meta("greenware_slots")
			for i in slots.size():
				if slots[i].slot == "sign":
					return [mi, i]
	return []


func _initialize() -> void:
	create_timer(25).timeout.connect(func(): quit(8))
	call_deferred("_run")


func _run() -> void:
	var args := OS.get_cmdline_user_args()
	if args[0] == "place":
		var asset := Bundle.import_bundle(args[1])
		root.add_child(asset)
		var surface := _sign(asset, 1)
		if surface.is_empty():
			quit(1)
			return
		var chosen := StandardMaterial3D.new()
		chosen.resource_name = "Store"
		surface[0].set_surface_override_material(surface[1], chosen)
		var packed := PackedScene.new()
		if packed.pack(asset) != OK or ResourceSaver.save(packed, PATH) != OK:
			quit(2)
			return
		quit()
		return
	var old: Node3D = load(PATH).instantiate()
	root.add_child(old)
	var far := _sign(old, 1)
	var mesh: MeshInstance3D = far[0]
	var paint := mesh.get_active_material(far[1])
	var separate := Bundle.import_bundle(args[2])
	if paint.resource_name != "Store" or not separate or not _sign(separate, 1).is_empty():
		quit(3)
		return
	separate.free()
	if Bundle.import_bundle(args[2], old) != null:
		quit(4)
		return
	var copy := mesh.duplicate()
	mesh.get_parent().add_child(copy)
	if Bundle.import_bundle(args[3], old) != null:
		quit(5)
		return
	copy.free()
	var replacement := Bundle.import_bundle(args[3], old)
	var fresh := _sign(replacement, 1)
	var near := _sign(replacement, 0)
	if fresh[0].get_active_material(fresh[1]) != paint or near[0].get_active_material(near[1]) == paint \
			or mesh.get_active_material(far[1]) != paint or _sign(old, 1)[0] != mesh:
		quit(6)
		return
	replacement.free()
	# A mesh-wide effect must not overwrite the surface it temporarily hides.
	mesh.material_override = StandardMaterial3D.new()
	if Bundle.import_bundle(args[3], old) != null or mesh.get_surface_override_material(far[1]) != paint:
		quit(10)
		return
	mesh.material_override = null
	# A surface can deliberately pin the material currently supplied by its role.
	var base := mesh.mesh.surface_get_material(far[1])
	mesh.set_surface_override_material(far[1], base)
	if Bundle.import_bundle(args[2], old) != null or mesh.get_surface_override_material(far[1]) != base:
		quit(7)
		return
	mesh.set_surface_override_material(far[1], null)
	var cleared := Bundle.import_bundle(args[2], old)
	if not cleared:
		quit(9)
		return
	cleared.free()
	print("revised")
	quit()
