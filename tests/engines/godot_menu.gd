@tool
extends EditorPlugin
## tests/engines/test_role_bindings.py, in Godot's own editor: Greenware's menu commands Greenware roles... and Bind
## Greenware materials by role, run on res://placed.tscn, which is then saved; res://menu.json says what happened.


func _enter_tree() -> void:
	_run.call_deferred()


func _run() -> void:
	while EditorInterface.get_resource_filesystem().is_scanning():
		await get_tree().process_frame
	var greenware: EditorPlugin = preload("res://addons/greenware/plugin.gd").new()
	EditorInterface.open_scene_from_path("res://placed.tscn")
	greenware._roles()
	var listed := EditorInterface.get_inspector().get_edited_object()
	greenware._bind()
	var saved := EditorInterface.save_scene()
	var f := FileAccess.open("res://menu.json", FileAccess.WRITE)
	f.store_string(JSON.stringify({"scene": String(EditorInterface.get_edited_scene_root().name), "saved": saved,
								   "listed": listed.resource_path if listed is Resource else ""}))
	f.close()
	greenware.free()
	get_tree().quit()
