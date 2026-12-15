extends SceneTree
const Bundle = preload("res://addons/greenware/greenware_bundle.gd")


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var good := args[0].path_join("ready")
	var placed := Bundle.import_bundle(good)
	root.add_child(placed)
	placed.position.x = 13
	var mesh := placed.find_children("*", "MeshInstance3D", true, false)[0] as MeshInstance3D
	var r := {"ready": mesh.mesh != null}
	var count := root.get_child_count()
	for folder in ["renamed", "broken", "overfull"]:
		var attempted := Bundle.import_bundle(args[0].path_join(folder), placed)
		r[folder + "_loads"] = Bundle.loaded.size()
		r[folder + "_refused"] = attempted == null
		if attempted != null:
			attempted.free()
	r["preserved"] = root.get_child_count() == count and placed.position.x == 13 and placed.is_ancestor_of(mesh)
	var again := Bundle.import_bundle(good, placed)
	r["again"] = again != null and Bundle.loaded.size() == 1
	if again != null:
		again.free()
	var output := FileAccess.open(args[1], FileAccess.WRITE)
	output.store_string(JSON.stringify(r))
	output.close()
	quit()
