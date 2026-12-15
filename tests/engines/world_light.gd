extends SceneTree
const Importer = preload("res://addons/greenware/greenware_scene.gd")


func _initialize() -> void:
	call_deferred("_show")


func _picture(folder, name):
	for i in 6:
		await RenderingServer.frame_post_draw
	var image := root.get_texture().get_image()
	image.save_png(folder.path_join(name + ".png"))


func _show():
	var args = OS.get_cmdline_user_args()
	var existing := WorldEnvironment.new()
	existing.environment = Environment.new()
	existing.environment.background_color = Color.REBECCA_PURPLE
	root.add_child(existing)
	var model := Importer.import_scene(args[0])
	if not model:
		quit(1)
		return
	root.add_child(model)
	var proposed := Importer.scene_environment(model)
	if not proposed:
		quit(2)
		return
	var env := proposed.environment
	var sun := proposed.get_node("Sun") as DirectionalLight3D
	var untouched := (root.world_3d.environment == existing.environment and existing.environment.background_color
		== Color.REBECCA_PURPLE and proposed.get_parent() == null and not existing.environment.fog_enabled)
	existing.free()
	root.add_child(proposed)
	var camera := Camera3D.new()
	root.add_child(camera)
	camera.current = true
	camera.fov = 39.
	root.msaa_3d = Viewport.MSAA_4X
	sun.shadow_enabled = true
	sun.directional_shadow_max_distance = 72.
	camera.look_at_from_position(Vector3(-7.5, 2.4, 10.8), Vector3(2.55, 2.85, -3.65))
	await _picture(args[1], "lake")
	env.fog_enabled = false
	await _picture(args[1], "dry")
	env.fog_enabled = true
	camera.look_at_from_position(Vector3(12., 12., 15.), Vector3(-.8, 2., -.5))
	await _picture(args[1], "hill")
	var sky := env.background_color.srgb_to_linear()
	var mist := env.fog_light_color.srgb_to_linear()
	var d := sun.global_basis.z
	var file := FileAccess.open(args[2], FileAccess.WRITE)
	file.store_string(JSON.stringify({"untouched": untouched, "placements": model.get_child_count(),
		"toward": [d.x, d.y, d.z], "energy": sun.light_energy, "density": env.fog_density,
		"depth": env.fog_mode == Environment.FOG_MODE_DEPTH, "start": env.fog_depth_begin,
		"end": env.fog_depth_end, "curve": env.fog_depth_curve,
		"sky": [sky.r, sky.g, sky.b], "mist": [mist.r, mist.g, mist.b]}))
	file.close()
	quit()
