extends SceneTree
const Bundle = preload("res://addons/greenware/greenware_bundle.gd")

func _initialize() -> void:
	create_timer(30).timeout.connect(func(): quit(8))
	call_deferred("_run")

func _run() -> void:
	var args := OS.get_cmdline_user_args()
	var file := "res://look.tscn"
	if args[0] == "place":
		var placed := Bundle.import_bundle(args[1])
		var holder := Node3D.new()
		holder.name = "Player"
		holder.position = Vector3(.6,2.35,-1.9)
		holder.rotation.y = .68
		root.add_child(holder)
		holder.add_child(placed)
		placed.owner = holder
		for node in placed.find_children("*", "", true, false):
			node.owner = holder
		var choice := StandardMaterial3D.new()
		choice.albedo_color = Color(.2,.5,1.)
		placed.find_child("jacket_a", true, false).set_surface_override_material(0, choice)
		placed.find_child("jacket_b", true, false).visible = false
		var packed := PackedScene.new()
		if packed.pack(holder) != OK or ResourceSaver.save(packed, file) != OK:
			quit(2)
			return
		quit()
		return
	var holder: Node3D = load(file).instantiate()
	root.add_child(holder)
	var placed := holder.get_child(0) as Node3D
	var revision := placed.get_meta("greenware_sidecar").fingerprint as String
	var coat := placed.find_child("jacket_a", true, false) as MeshInstance3D
	var paint := coat.get_active_material(0)
	var tall := coat.mesh.get_aabb().size.y
	if args[0] == "revise":
		for candidate in [args[2],args[3]]:
			if Bundle.import_bundle(candidate, placed) != null or holder.get_child(0) != placed \
					or coat.mesh.get_aabb().size.y != tall or coat.get_active_material(0) != paint:
				quit(3)
				return
		var next := Bundle.import_bundle(args[4], placed)
		if not next or next.find_child("jacket_a",true,false).get_active_material(0) != paint \
				or next.get_meta("greenware_sidecar").fingerprint == revision:
			quit(4)
			return
		holder.remove_child(placed)
		holder.add_child(next)
		next.owner = holder
		for node in next.find_children("*","",true,false):
			node.owner = holder
		placed.free()
		var packed := PackedScene.new()
		if packed.pack(holder) != OK or ResourceSaver.save(packed,file) != OK:
			quit(5)
			return
		quit()
		return
	var other := placed.find_child("jacket_b",true,false) as MeshInstance3D
	var result := {"size":tall, "depth":coat.mesh.get_aabb().size.z,
		"vertices":coat.mesh.surface_get_array_len(0), "revision":revision, "both":paint != other.get_active_material(0),
		"visible":coat.visible and not other.visible, "paint":paint.albedo_color.to_html(false),
		"position":Array([holder.position.x,holder.position.y,holder.position.z]), "yaw":holder.rotation.y}
	var out := FileAccess.open("res://" + args[0] + ".json", FileAccess.WRITE)
	out.store_string(JSON.stringify(result))
	out.close()
	quit()
