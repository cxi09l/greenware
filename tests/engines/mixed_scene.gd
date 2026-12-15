extends SceneTree

const Importer = preload("res://addons/greenware/greenware_scene.gd")
const SAVE := "res://depot.tscn"


func _coat(node: Node) -> MeshInstance3D:
	for child in node.find_children("*", "MeshInstance3D", true, false):
		if child.get_meta("greenware_swap_slot", "") == "coat":
			return child
	return null


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var phase := args[0]
	var data := {"pid": OS.get_process_id()}
	var holder: Node3D
	if phase == "place":
		holder = Node3D.new()
		holder.name = "Game"
		var placed := Importer.import_scene(args[1])
		if not placed:
			quit(1)
			return
		holder.add_child(placed)
		Importer.own_scene(placed, holder)
		var coat := _coat(placed.get_node("milo"))
		coat.visible = false
		var material := StandardMaterial3D.new()
		material.resource_name = "NightShift"
		material.albedo_color = Color.PURPLE
		coat.set_surface_override_material(0, material)
		var marker := Marker3D.new()
		marker.name = "Ticket"
		placed.get_node("milo").find_child("socket_grip", true, false).add_child(marker)
		marker.owner = holder
		var door := placed.get_node("desk/door") as Node3D
		door.name = "MyDoor"
		door.rotation.y = .67
	else:
		holder = load(SAVE).instantiate()
	root.add_child(holder)
	var placed := holder.get_node("depot") as Node3D
	var desk := placed.get_node("desk") as MeshInstance3D
	var door := desk.get_node("MyDoor") as MeshInstance3D
	var a := _coat(placed.get_node("milo"))
	var b := _coat(placed.get_node("claude"))
	var left := a.get_node(a.skeleton) as Skeleton3D
	var right := b.get_node(b.skeleton) as Skeleton3D
	if phase == "update":
		var old := desk.mesh
		var old_coat := a.mesh
		var joint := left.find_bone("spine")
		var pose := Quaternion(Vector3.RIGHT, .31)
		left.set_bone_pose_rotation(joint, pose)
		data.independent = not right.get_bone_pose_rotation(joint).is_equal_approx(pose)
		data.refused = (not Importer.update_scene(placed, args[3]) and desk.mesh == old
			and a.mesh == old_coat and a.get_node(a.skeleton) == left)
		data.retry = Importer.update_scene(placed, args[2])
		data.kept = (desk.mesh != old and old_coat != a.mesh and a == _coat(placed.get_node("milo"))
			and a.get_node(a.skeleton) == left and left.get_bone_pose_rotation(joint).is_equal_approx(pose)
			and door == desk.get_node("MyDoor"))
	var mat := a.get_surface_override_material(0)
	data.overrides = (not a.visible and b.visible and mat != null and mat.resource_name == "NightShift"
		and b.get_surface_override_material(0) == null)
	data.shared = a.mesh == b.mesh
	data.linked = left != right and left == a.get_parent() and right == b.get_parent() and a.skin != null
	var one := left.find_child("socket_grip", true, false)
	var two := right.find_child("socket_grip", true, false)
	data.socket = one != null and two != null and one.has_node("Ticket") and not two.has_node("Ticket")
	var reference := Importer.import_scene(args[1] if phase == "place" else args[2])
	data.pivot = reference != null and door.position.is_equal_approx(reference.get_node("desk/door").position)
	if reference:
		reference.free()
	data.added = placed.has_node("door/door") and placed.get_node("door").mesh == desk.mesh
	data.hinge = is_equal_approx(door.rotation.y, .67)
	data.width = a.mesh.get_aabb().size.x
	if phase != "reopen":
		var saved := PackedScene.new()
		data.packed = saved.pack(holder)
		data.saved = ResourceSaver.save(saved, SAVE)
	var file := FileAccess.open(args[4], FileAccess.WRITE)
	file.store_string(JSON.stringify(data))
	file.close()
	quit(0)
