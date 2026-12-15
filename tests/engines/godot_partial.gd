extends SceneTree
## Runs in a dedicated Godot process for one phase of the partial-import check (the audit's H4, M0-16 review #3).
##   godot --headless --path <project> --script res://godot_partial.gd -- <phase> <good> <broken> <out.json>
## place  - a scene holding the potted reeds (four levels); then the same bundle missing level 2, which must
##          return null and add nothing; the scene is saved.
## reopen - a fresh process: the saved scene still holds one model with levels 0 to 3; then the whole bundle
##          imports again (the retry), with all four.

const GreenwareBundle = preload("res://addons/greenware/greenware_bundle.gd")
const SCENE := "res://placed.tscn"


func _levels(model: Node) -> Array:
	var out := []
	for child in model.get_children():
		if child.has_meta("greenware_level"):
			out.append(int(child.get_meta("greenware_level")))
	return out


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var phase: String = args[0]
	var result := {"phase": phase, "pid": OS.get_process_id()}
	if phase == "place":
		var holder := Node3D.new()
		holder.name = "Placed"
		root.add_child(holder)
		var model := GreenwareBundle.import_bundle(args[1])
		holder.add_child(model)
		GreenwareBundle._own(model, holder)
		var partial := GreenwareBundle.import_bundle(args[2])
		result["partial_returned"] = partial != null
		if partial != null:
			partial.free()
		result["children"] = holder.get_child_count()
		result["levels"] = _levels(holder.get_child(0))
		var scene := PackedScene.new()
		result["packed"] = scene.pack(holder)
		result["saved"] = ResourceSaver.save(scene, SCENE)
		holder.free()
	else:
		var holder: Node = (load(SCENE) as PackedScene).instantiate()
		result["children"] = holder.get_child_count()
		result["levels"] = _levels(holder.get_child(0))
		var retry := GreenwareBundle.import_bundle(args[1])
		result["retry_levels"] = _levels(retry) if retry != null else null
		if retry != null:
			retry.free()
		holder.free()
	var f := FileAccess.open(args[3], FileAccess.WRITE)
	f.store_string(JSON.stringify(result))
	f.close()
	quit(0)
