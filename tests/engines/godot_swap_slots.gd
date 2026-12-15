extends SceneTree
## M1-51 in Godot: place the skier, show jacket_a and hide jacket_b, seek the test clip to its combined pose, record
## each skinned mesh, draw the picture, and save the placed scene as a .tscn; or reopen that file and do the same.
##   godot --path <project> --position -4000,-4000 --resolution 512x512 --script res://godot_swap_slots.gd -- \
##       <phase> <bundle> <work> <at>
## A renderer is needed: Godot bakes a skinned mesh's pose only with one.

const GreenwareBundle = preload("res://addons/greenware/greenware_bundle.gd")
const PLACE := Vector3(0.75, 0.0, 0.25)  # glTF's frame, which is Godot's

var _phase := ""
var _work := ""
var _at := 0.0
var _node: Node3D
var _frames := 0
var _cam: Camera3D


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	_phase = args[0]
	_work = args[2]
	_at = float(args[3])
	if _phase == "place":
		_node = GreenwareBundle.import_bundle(args[1])
		if _node == null:
			quit(1)
			return
		_node.position = PLACE
		_node.find_child("jacket_b", true, false).visible = false
		_node.find_child("jacket_a", true, false).visible = true
	else:
		var packed: PackedScene = load(_work.path_join("skier.tscn"))
		if packed == null:
			quit(1)
			return
		_node = packed.instantiate()
	root.add_child(_node)
	var player: AnimationPlayer = _node.find_children("*", "AnimationPlayer", true, false)[0]
	player.play("test")
	player.pause()
	player.seek(_at, true)
	_cam = Camera3D.new()
	_cam.fov = 39.6
	root.add_child(_cam)
	_cam.current = true
	var sun := DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-50, -35, 0)
	root.add_child(sun)
	var env := WorldEnvironment.new()
	env.environment = Environment.new()
	env.environment.background_mode = Environment.BG_COLOR
	env.environment.background_color = Color(0.35, 0.38, 0.42)
	env.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.environment.ambient_light_color = Color(0.3, 0.31, 0.33)
	root.add_child(env)


func _vec(v: Vector3) -> Array:
	return [v.x, v.y, v.z]


func _record() -> Dictionary:
	var back := _node.global_transform.affine_inverse()
	var out := []
	for mi in _node.find_children("*", "MeshInstance3D", true, false):
		if mi.skin == null:
			continue
		var rest := []
		var posed := []
		var baked: ArrayMesh = mi.bake_mesh_from_current_skeleton_pose()
		for s in mi.mesh.get_surface_count():
			for v in mi.mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]:
				rest.append(_vec(v))
			for v in baked.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]:
				posed.append(_vec(back * (mi.global_transform * v)))
		var bound: Node = mi.get_node_or_null(mi.skeleton)
		var joints := []
		for b in mi.skin.get_bind_count():
			var named: StringName = mi.skin.get_bind_name(b)
			joints.append(String(named) if named != &"" else bound.get_bone_name(mi.skin.get_bind_bone(b)))
		out.append({"object": String(mi.name),
			"slot": mi.get_meta("greenware_swap_slot") if mi.has_meta("greenware_swap_slot") else null,
			"mesh": mi.mesh.resource_name, "visible": mi.is_visible_in_tree(),
			"skeleton": String(_node.get_path_to(bound)) if bound != null else "", "joints": joints,
			"rest": rest, "posed": posed})
	out.sort_custom(func(a, b): return String(a["object"]) < String(b["object"]))
	return {"pid": OS.get_process_id(), "engine": Engine.get_version_info()["string"], "phase": _phase, "at": _at,
		"placed": _vec(_node.position), "objects": out}


## Frame the shown meshes as the pose has bent them.
func _frame() -> void:
	var box := AABB()
	var first := true
	for mi in _node.find_children("*", "MeshInstance3D", true, false):
		if mi.skin == null or not mi.is_visible_in_tree():
			continue
		var baked: ArrayMesh = mi.bake_mesh_from_current_skeleton_pose()
		for s in baked.get_surface_count():
			for v in baked.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]:
				var w: Vector3 = mi.global_transform * v
				box = AABB(w, Vector3.ZERO) if first else box.expand(w)
				first = false
	var centre := box.get_center()
	var radius := maxf(0.05, box.size.length() / 2.0)
	_cam.look_at_from_position(centre + Vector3(-0.55, 0.45, 1.0).normalized() * radius * 3.0, centre, Vector3.UP)


func _process(_delta: float) -> bool:
	_frames += 1
	if _frames == 5:
		_frame()
	if _frames < 10:
		return false
	var f := FileAccess.open(_work.path_join(_phase + ".json"), FileAccess.WRITE)
	f.store_string(JSON.stringify(_record()))
	f.close()
	if root.get_texture().get_image().save_png(_work.path_join(_phase + ".png")) != OK:
		quit(1)
		return true
	if _phase == "place":
		var packed := PackedScene.new()
		if packed.pack(_node) != OK or ResourceSaver.save(packed, _work.path_join("skier.tscn")) != OK:
			quit(1)
			return true
	quit(0)
	return true
