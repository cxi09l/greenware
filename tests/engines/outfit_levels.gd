extends SceneTree

const Bundle = preload("res://addons/greenware/greenware_bundle.gd")


func _initialize() -> void:
	create_timer(25).timeout.connect(func(): quit(8))
	call_deferred("_run")


func _run():
	var args := OS.get_cmdline_user_args()
	var old: Node3D = Bundle.import_bundle(args[0])
	root.add_child(old)
	var first := old.get_child(0).find_child("short_coat", true, false) as MeshInstance3D
	first.visible = false
	var paint := StandardMaterial3D.new()
	first.set_surface_override_material(0, paint)
	assert(Bundle.set_slot_visible(old, "long_coat", false) == 2)
	var next: Node3D = Bundle.import_bundle(args[1], old)
	root.add_child(next)
	assert(next.get_child(0).find_child("short_coat", true, false).get_active_material(0) == paint)
	assert(next.get_child(0).find_child("long_coat", true, false).get_active_material(0) != paint)
	var packed := PackedScene.new()
	assert(packed.pack(next) == OK)
	var copy := packed.instantiate()
	root.add_child(copy)
	var skeletons := copy.find_children("*", "Skeleton3D", true, false)
	assert(skeletons.size() == 1)
	assert(copy.find_children("*", "AnimationPlayer", true, false).size() == 1)
	for i in 3:
		var level := copy.get_child(i)
		var coat := level.find_child("short_coat", true, false) as MeshInstance3D
		assert(coat.visible == (i == 1))
		assert(not level.find_child("long_coat", true, false).visible)
		assert(coat.get_node(coat.skeleton) == skeletons[0])
	assert(Bundle.set_slot_visible(copy, "short_coat", true) == 3)
	assert(not first.visible)
	print("revised")
	quit()
