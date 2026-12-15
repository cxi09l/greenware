extends SceneTree

const Bundle = preload("res://addons/greenware/greenware_bundle.gd")


func _initialize():
	call_deferred("_run")


func _vec(node: Node3D) -> Array:
	var p := node.global_position
	return [p.x, p.y, p.z]


func _own(node: Node, holder: Node3D):
	node.owner = holder
	for child in node.get_children():
		_own(child, holder)


func _run():
	quit(0 if _exercise() else 1)


func _refuses(folder: String, asset: Node3D, near: Node3D, far: Node3D) -> bool:
	var before := [near.transform, far.transform, asset.get_meta("greenware_pose", {}).duplicate()]
	var bad := Bundle.import_bundle(folder, asset)
	if bad:
		bad.free()
		return false
	return asset.is_inside_tree() and before == [near.transform, far.transform, asset.get_meta("greenware_pose", {})]


func _protect(folder: String, asset: Node3D) -> Node3D:
	var near := asset.get_node("dock/swing/extend") as Node3D
	var far := asset.get_node("dock_L1/swing/extend") as Node3D
	var rail := far.get_parent()
	var later := folder.path_join("later")
	if not _refuses(folder.path_join("limited"), asset, near, far):
		return null
	var home := far.transform
	far.position.x += .02
	if not _refuses(later, asset, near, far):
		return null
	far.transform = home
	var poses: Dictionary = asset.get_meta("greenware_pose")
	asset.remove_meta("greenware_pose")
	if not _refuses(later, asset, near, far):
		return null
	asset.set_meta("greenware_pose", poses)
	far.reparent(rail.get_parent(), false)
	var before := near.transform
	if Bundle.set_joint(asset, "extend", .07) or near.transform != before or not _refuses(later, asset, near, far):
		return null
	far.reparent(rail, false)
	var copy := far.duplicate()
	rail.add_child(copy, true)
	if Bundle.set_joint(asset, "extend", .07) or near.transform != before:
		return null
	copy.free()
	var rest: Transform3D = far.get_meta("greenware_joint_rest")
	far.set_meta("greenware_joint_rest", Transform3D(Basis.IDENTITY, Vector3(NAN, 0, 0)))
	if Bundle.set_joint(asset, "extend", .07) or near.transform != before:
		return null
	far.set_meta("greenware_joint_rest", rest)
	var guest := Bundle.import_bundle(folder.path_join("start"))
	var paint := StandardMaterial3D.new()
	for mi in guest.find_children("*", "MeshInstance3D", true, false):
		for surface in mi.mesh.get_surface_count():
			mi.set_surface_override_material(surface, paint)
	rail.add_child(guest)
	if not Bundle.set_joint(asset, "extend", .15):
		return null
	var next := Bundle.import_bundle(later, asset)
	if not next or guest.get_parent() != rail or guest.get_meta("greenware_pose", {}).has("extend"):
		return null
	for mi in next.find_children("*", "MeshInstance3D", true, false):
		for surface in mi.mesh.get_surface_count():
			if mi.get_active_material(surface) == paint:
				return null
	guest.free()
	return next


func _exercise() -> bool:
	var args := OS.get_cmdline_user_args()
	var phase := args[0]
	var folder := args[1]
	var holder: Node3D
	var asset: Node3D
	if phase == "place":
		holder = Node3D.new()
		holder.position = Vector3(1, .25, .8)
		holder.rotation.y = PI/2
		var own := Node.new()
		own.name = "route"
		own.set_meta("tag", 42)
		holder.add_child(own)
		asset = Bundle.import_bundle(folder.path_join("start"))
		if not asset:
			return false
		holder.add_child(asset)
	else:
		holder = load("res://placed.tscn").instantiate()
		asset = holder.get_node("dock")
	root.add_child(holder)
	if phase == "place":
		for i in 2:
			if not Bundle.set_joint(asset, "swing", 90) or not Bundle.set_joint(asset, "extend", .15):
				return false
	elif phase == "revised":
		var next := _protect(folder, asset)
		if not next:
			printerr("lost a project edit or accepted damaged pose data")
			return false
		asset.free()
		holder.add_child(next)
		asset = next
	var tip := asset.find_child("socket_tip", true, false) as Node3D
	var before := tip.global_position
	if phase == "revised":
		if not Bundle.set_joint(asset, "swing", 0) or not Bundle.set_joint(asset, "extend", 0):
			return false
		if tip.global_position.distance_to(Vector3(1.52,.75,.7)) > .00001:
			return false
		if not Bundle.set_joint(asset, "swing", 90) or not Bundle.set_joint(asset, "extend", .15):
			return false
	if Bundle.set_joint(asset, "missing", 0) or Bundle.set_joint(asset, "swing", NAN) or Bundle.set_joint(asset, "extend", .16):
		return false
	var cars := []
	var far: Node3D
	for level in asset.get_children():
		if level.has_meta("greenware_level"):
			far = level.find_child("extend", true, false)
			cars.append(_vec(far))
	var parent := far.get_parent()
	parent.remove_child(far)
	if Bundle.set_joint(asset, "extend", .07):
		return false
	parent.add_child(far)
	if tip.global_position.distance_to(before) > .00001:
		return false
	var shapes := asset.find_children("truck", "CollisionShape3D", true, false)
	if shapes.size() != 1:
		return false
	var report := {"tip": _vec(tip), "blocker": _vec(shapes[0]), "refused": true,
		"cars": cars, "tag": holder.get_node("route").get_meta("tag")}
	for child in holder.get_children():
		_own(child, holder)
	var packed := PackedScene.new()
	if packed.pack(holder) != OK or ResourceSaver.save(packed, "res://placed.tscn") != OK:
		return false
	var file := FileAccess.open("res://"+phase+".json", FileAccess.WRITE)
	file.store_string(JSON.stringify(report, "  ", true, true))
	return true
