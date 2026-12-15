extends SceneTree

const Importer = preload("res://addons/greenware/greenware_scene.gd")
const SAVE := "res://project.tscn"


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var phase: String = args[0]
	var data := {"pid": OS.get_process_id()}
	var holder: Node3D
	if phase == "place":
		holder = Node3D.new()
		holder.name = "Map"
		root.add_child(holder)
		var imported := Importer.import_scene(args[1])
		if not imported:
			quit(1)
			return
		holder.add_child(imported)
		Importer.own_scene(imported, holder)
		imported.name = "Square"
		imported.position = Vector3(8, .5, 1)
		var seat := imported.get_node("near") as MeshInstance3D
		seat.name = "Reserved"
		seat.position = Vector3(5, 1, 2)
		var marker := Marker3D.new()
		marker.name = "Handle"
		seat.add_child(marker)
		marker.owner = holder
		marker.position = Vector3(.4, 1, 0)
		var mat := StandardMaterial3D.new()
		mat.resource_name = "Upholstery"
		mat.albedo_color = Color.INDIGO
		seat.set_surface_override_material(1, mat)
		# A project may change the surface shared by every seat as well as
		# override one instance. This must survive a restart and a refused revision.
		var wood := StandardMaterial3D.new()
		wood.resource_name = "PrivateMapWood"
		seat.mesh.surface_set_material(0, wood)
		imported.get_node("far").visible = false
	else:
		holder = load(SAVE).instantiate()
		root.add_child(holder)
	var placed := holder.get_node("Square") as Node3D
	var old := placed.get_node("Reserved") as MeshInstance3D
	var far := placed.get_node("far") as MeshInstance3D
	if phase == "update":
		var mesh := old.mesh
		data.refused = not Importer.update_scene(placed, args[3]) and old.mesh == mesh and far.position.x == 0.
		var wood := mesh.surface_get_material(0)
		data.shared_edit = (not Importer.update_scene(placed, args[2]) and old.mesh == mesh and far.mesh == mesh
			and wood.resource_name == "PrivateMapWood" and far.mesh.surface_get_material(0) == wood
			and not placed.has_node("end") and not old.get_surface_override_material(1) == null)
		var original: Material = mesh.get_meta("greenware_bindings")[0]
		mesh.surface_set_material(0, original)
		var paint: Color = original.albedo_color
		original.albedo_color = Color.GREEN
		data.repaint = not Importer.update_scene(placed, args[2]) and old.mesh == mesh and original.albedo_color == Color.GREEN
		original.albedo_color = paint
		var copy := Importer.import_scene(args[1])
		var changed: ArrayMesh = copy.get_node("far").mesh
		var arrays := []
		var materials := []
		for n in changed.get_surface_count():
			arrays.append(changed.surface_get_arrays(n))
			materials.append(changed.surface_get_material(n))
		var vertices: PackedVector3Array = arrays[0][Mesh.ARRAY_VERTEX]
		vertices[0] += Vector3.RIGHT
		arrays[0][Mesh.ARRAY_VERTEX] = vertices
		changed.clear_surfaces()
		for n in arrays.size():
			changed.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays[n])
			changed.surface_set_material(n, materials[n])
		data.geometry = (not Importer.update_scene(copy, args[2]) and copy.get_node("far").mesh == changed
			and changed.surface_get_arrays(0)[Mesh.ARRAY_VERTEX][0] == vertices[0] and not copy.has_node("end"))
		copy.free()
		var customer := Node3D.new()
		customer.name = "end"
		placed.add_child(customer)
		data.protected_owned = not Importer.update_scene(placed, args[2]) and old.mesh == mesh and far.mesh == mesh
		customer.free()
		data.retry = Importer.update_scene(placed, args[2])
		data.same_node = placed.get_node("Reserved") == old and placed.get_node("far") == far
	var override := old.get_surface_override_material(1)
	data.kept = (placed.position == Vector3(8, .5, 1) and old.position == Vector3(5, 1, 2) and not far.visible
		and old.has_node("Handle") and old.get_node("Handle").position.is_equal_approx(Vector3(.4, 1, 0))
		and override != null and override.resource_name == "Upholstery" and far.get_surface_override_material(1) == null)
	data.shared = old.mesh == far.mesh
	data.other_x = far.position.x
	data.width = old.mesh.get_aabb().size.x
	data.new_seat = placed.has_node("end") and placed.get_node("end").mesh == old.mesh
	if phase != "reopen":
		var saved := PackedScene.new()
		data.packed = saved.pack(holder)
		data.saved = ResourceSaver.save(saved, SAVE)
	var file := FileAccess.open(args[4], FileAccess.WRITE)
	file.store_string(JSON.stringify(data))
	file.close()
	holder.free()
	quit()
