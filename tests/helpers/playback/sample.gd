extends SceneTree
const Bundle = preload("res://addons/greenware/greenware_bundle.gd")

func points(node: Node, baked: bool) -> Array:
	var out := []
	for mi in node.find_children("*", "MeshInstance3D", true, false):
		if mi.skin == null:
			continue
		var mesh: Mesh = mi.bake_mesh_from_current_skeleton_pose() if baked else mi.mesh
		for i in mesh.get_surface_count():
			for vert in mesh.surface_get_arrays(i)[Mesh.ARRAY_VERTEX]:
				var v: Vector3 = mi.global_transform * vert
				out.append([v.x, -v.z, v.y])
	return out

func _initialize():
	call_deferred("run")

func run():
	var folder := OS.get_cmdline_user_args()[0]
	var report := {}
	for bits in ["8","16"]:
		var node := Bundle.import_bundle(folder.path_join(bits))
		root.add_child(node)
		await process_frame
		var player: AnimationPlayer = node.find_children("*","AnimationPlayer",true,false)[0]
		var result := {"rest":points(node,false)}
		for clip in ["bend","lift"]:
			if not player.has_animation(clip):
				quit(1)
				return
			player.play(clip)
			player.pause()
			result[clip] = []
			for t in [0.25,0.5]:
				player.seek(t,true)
				await process_frame
				await process_frame
				result[clip].append(points(node,true))
			player.seek(0,true)
		report[bits] = result
		node.queue_free()
	var f := FileAccess.open(folder.path_join("godot.json"), FileAccess.WRITE)
	f.store_string(JSON.stringify(report,"",true,true))
	f.close()
	quit()
