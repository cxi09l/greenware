@tool
extends EditorPlugin
## Adds to Project > Tools: Import Greenware bundle..., which places a bundle's asset in the open scene; Greenware
## roles..., which opens the project's own materials by role; and Bind Greenware materials by role, which binds them
## again to every Greenware asset in the open scene.

var _dialog: EditorFileDialog


func _enter_tree() -> void:
	_dialog = EditorFileDialog.new()
	_dialog.file_mode = EditorFileDialog.FILE_MODE_OPEN_FILE
	_dialog.access = EditorFileDialog.ACCESS_FILESYSTEM
	_dialog.add_filter("*.gw.json", "Greenware sidecar")
	_dialog.file_selected.connect(_on_file)
	EditorInterface.get_base_control().add_child(_dialog)
	add_tool_menu_item("Import Greenware bundle...", func(): _dialog.popup_file_dialog())
	add_tool_menu_item("Greenware roles...", _roles)
	add_tool_menu_item("Bind Greenware materials by role", _bind)


func _exit_tree() -> void:
	remove_tool_menu_item("Import Greenware bundle...")
	remove_tool_menu_item("Greenware roles...")
	remove_tool_menu_item("Bind Greenware materials by role")
	_dialog.queue_free()


func _on_file(path: String) -> void:
	var node := (preload("greenware_scene.gd").import_scene(path.get_base_dir())
			if path.ends_with(".scene.gw.json") else GreenwareBundle.import_bundle(path.get_base_dir()))
	if node == null:
		return  # the importer has said why; the scene is left as it was
	var scene_root := EditorInterface.get_edited_scene_root()
	if scene_root == null:
		node.free()
		push_error("greenware: open a scene to import into")
		return
	if scene_root:
		scene_root.add_child(node)
		GreenwareBundle._own(node, scene_root)  # every level and every moving part's node, so all of it saves


func _roles() -> void:
	if not ResourceLoader.exists(GreenwareBundle.ROLES):
		ResourceSaver.save(preload("greenware_roles.gd").new(), GreenwareBundle.ROLES)
		EditorInterface.get_resource_filesystem().scan()
	EditorInterface.edit_resource(load(GreenwareBundle.ROLES))


func _bind() -> void:
	var scene_root := EditorInterface.get_edited_scene_root()
	if scene_root == null:
		return
	for asset in [scene_root] + scene_root.find_children("*", "Node3D", true, false):
		if asset.has_meta("greenware_sidecar"):
			GreenwareBundle.bind_roles(asset)
	EditorInterface.mark_scene_as_unsaved()
