extends SceneTree
const Bundle = preload("res://addons/greenware/greenware_bundle.gd")


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var cases := args[0]
	var results := {}
	for bad in args.slice(2):
		var before := root.get_child_count()
		var candidate := Bundle.import_bundle(cases.path_join(bad))
		results[bad] = {
			"rejected": candidate == null,
			"unplaced": root.get_child_count() == before and Bundle.loaded.is_empty(),
		}
		if candidate:
			candidate.free()
	for good in ["good", "runtime"]:
		var model := Bundle.import_bundle(cases.path_join(good))
		if model == null or model.find_children("*", "MeshInstance3D", true, false).is_empty():
			quit(2)
			return
		results[good] = Bundle.loaded.duplicate(true)
		model.free()
	var out := FileAccess.open(args[1], FileAccess.WRITE)
	out.store_string(JSON.stringify(results))
	out.close()
	quit()
