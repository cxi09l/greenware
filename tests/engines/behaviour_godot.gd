extends SceneTree

const Bundle = preload("res://addons/greenware/greenware_bundle.gd")
const Behaviour = preload("res://addons/greenware/greenware_behaviour.gd")


func _initialize():
	create_timer(45).timeout.connect(func(): quit(9))
	call_deferred("_sample")


func _sample():
	var args := OS.get_cmdline_user_args()
	var rd := RenderingServer.create_local_rendering_device()
	if rd == null:
		push_error("The compute check needs the Vulkan or Direct3D rendering device.")
		quit(4)
		return
	var src := RDShaderSource.new()
	src.source_compute = "#version 450\n" + FileAccess.get_file_as_string(Behaviour.LIBRARY) + """
layout(local_size_x=1, local_size_y=1, local_size_z=1) in;
layout(set=0,binding=0,std430) readonly buffer Cases { vec4 cases[]; };
layout(set=0,binding=1,std430) writeonly buffer Results { vec4 results[]; };
void main(){
    uint i = gl_GlobalInvocationID.x;
    uint k = 5u * i;
    vec3 motion = gw_offset(cases[k],cases[k+1u],cases[k+2u]);
    vec3 colour = gw_colour_ramp(cases[k].z + motion.z, cases[k+3u], cases[k+4u]);
    results[2u*i] = vec4(motion,1.0);
    results[2u*i+1u] = vec4(colour,1.0);
}
"""
	var spv := rd.shader_compile_spirv_from_source(src)
	if spv.compile_error_compute != "":
		push_error(spv.compile_error_compute)
		quit(2)
		return
	var shader := rd.shader_create_from_spirv(spv)
	var rows := FileAccess.get_file_as_bytes(args[1])
	var count := int(rows.size()/80)
	var input := rd.storage_buffer_create(rows.size(),rows)
	var output := rd.storage_buffer_create(32*count)
	var bindings := []
	for buf in [input,output]:
		var binding := RDUniform.new()
		binding.uniform_type = RenderingDevice.UNIFORM_TYPE_STORAGE_BUFFER
		binding.binding = bindings.size()
		binding.add_id(buf)
		bindings.append(binding)
	var uniforms := rd.uniform_set_create(bindings,shader,0)
	var pipeline := rd.compute_pipeline_create(shader)
	var work := rd.compute_list_begin()
	rd.compute_list_bind_compute_pipeline(work,pipeline)
	rd.compute_list_bind_uniform_set(work,uniforms,0)
	rd.compute_list_dispatch(work,count,1,1)
	rd.compute_list_end()
	rd.submit()
	rd.sync()
	var received := rd.buffer_get_data(output)
	for item in [pipeline,uniforms,input,output,shader]:
		rd.free_rid(item)
	rd.free()

	var side := Bundle.read_sidecar(args[0])
	var plant := Bundle.import_bundle(args[0])
	root.add_child(plant)
	var materials := []
	for mesh in plant.find_children("*", "MeshInstance3D", true, false):
		var level: int = mesh.get_meta("greenware_level",0)
		if level != 0:
			continue
		for k in mesh.mesh.get_surface_count():
			var made := Behaviour.for_surface(side, mesh, k)
			if made == null or made.shader.get_shader_uniform_list().is_empty():
				quit(3)
				return
			mesh.set_surface_override_material(k, made)
			materials.append(made)
	if materials.is_empty():
		quit(4)
		return
	var sun := DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-20, 15, 0)
	sun.light_energy = 2.3
	root.add_child(sun)
	var camera := Camera3D.new()
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.size = 2.2
	root.add_child(camera)
	camera.position = Vector3(.55,1.3,5)
	camera.look_at(Vector3(0,.87,0))
	camera.current = true
	for k in range(3):
		for material in materials:
			material.set_shader_parameter("control", Vector4(0,1.9,[0.,.5,.75][k],.5*k))
		for frame in range(5):
			await process_frame
		await RenderingServer.frame_post_draw
		var shot := root.get_texture().get_image()
		if shot.save_png(args[3].path_join("godot-%d.png" % k)) != OK:
			quit(5)
			return
	# The project replaced the base before turning on motion. Keep its colour and texture
	# through a save, a reload, and a revision that also changes the underlying data.
	var custom := StandardMaterial3D.new()
	custom.albedo_color = Color(.91, .13, .23, 1)
	var image := Image.create(2, 2, false, Image.FORMAT_RGBA8)
	image.fill(Color(.5, 1, .5))
	custom.albedo_texture = ImageTexture.create_from_image(image)
	for mesh in plant.find_children("*", "MeshInstance3D", true, false):
		if mesh.get_meta("greenware_level", 0) != 0:
			continue
		var old = mesh.get_active_material(0)
		mesh.set_surface_override_material(0, custom)
		var wrapped := Behaviour.for_surface(side, mesh, 0)
		wrapped.set_shader_parameter("control", old.get_shader_parameter("control"))
		mesh.set_surface_override_material(0, wrapped)
		materials[materials.find(old)] = wrapped
		break
	for mat in materials:
		mat.set_shader_parameter("rough", .37)
	var packed := PackedScene.new()
	if packed.pack(plant) != OK or ResourceSaver.save(packed, "res://strip.tscn") != OK:
		quit(6)
		return
	var reopened: Node3D = load("res://strip.tscn").instantiate()
	var update := Bundle.import_bundle(args[4], reopened)
	if update == null:
		quit(7)
		return
	var found := 0
	var kept_custom := 0
	for mesh in update.find_children("*", "MeshInstance3D", true, false):
		for k in mesh.mesh.get_surface_count():
			var mat = mesh.get_active_material(k)
			if not mat is ShaderMaterial:
				continue
			var control: Vector4 = mat.get_shader_parameter("control")
			var table: Texture2D = mat.get_shader_parameter("families")
			var entry := table.get_image().get_pixel(1,0)
			var tip: Vector4 = mat.get_shader_parameter("top_tint")
			var base: Color = mat.get_shader_parameter("base")
			if base.is_equal_approx(custom.albedo_color):
				var tex: Texture2D = mat.get_shader_parameter("base_map")
				if tex == null or tex.get_image().get_data() != image.get_data():
					quit(11)
					return
				kept_custom += 1
			if not is_equal_approx(control.y, 2.4) or control.z != .75 or control.w != 1.0 \
					or not is_equal_approx(mat.get_shader_parameter("rough"), .37) \
					or not is_equal_approx(tip.z, .98) or not is_equal_approx(entry.r, .39) or entry.g != 1.0:
				print("Unexpected revised controls ", control, " entry ", entry, " tip ", tip)
				quit(8)
				return
			found += 1
	if kept_custom != 1 or found != materials.size() or not is_equal_approx(materials[0].get_shader_parameter("control").y, 1.9):
		quit(10)
		return
	update.free()
	reopened.free()
	var file := FileAccess.open(args[2],FileAccess.WRITE)
	file.store_buffer(received)
	file.close()
	quit()
