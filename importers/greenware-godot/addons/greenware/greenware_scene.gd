@tool
class_name GreenwareScene
extends RefCounted
## Full-detail, keyed scene import. The returned root is detached. The project decides where it goes.
const Nodes = preload("greenware_scene_nodes.gd")
const Bundle = preload("greenware_bundle.gd")


static func _refuse(why: String, detached: Node = null) -> Node3D:
	if detached != null:
		detached.free()
	push_error("Greenware scene: %s. Rebuild the scene with a unique key on every placement, or import its assets individually." % why)
	return null


static func import_scene(folder: String) -> Node3D:
	Bundle.loaded.clear()
	var pin := {}
	var side := Bundle.read_sidecar(folder, pin)
	var id = side.get("scene")
	var valid := RegEx.create_from_string("^[A-Za-z][A-Za-z0-9_-]{0,63}$")
	if side.get("greenware") != "scene-sidecar-1" or typeof(id) != TYPE_STRING or not valid.search(id) \
			or pin.file != id + ".scene.gw.json" or side.has("failed") or not side.get("placements") is Array \
			or side.placements.is_empty() or not side.get("assets") is Array or side.get("glb") != id + ".scene.glb" \
			or side.get("files") != id + ".scene.files.json":
		return _refuse("Expected a successful Greenware scene")
	var inventory = JSON.parse_string(FileAccess.get_file_as_string(folder.path_join(side.files)))
	if not inventory is Dictionary or inventory.get("greenware") != "scene-files-1" or inventory.get("scene") != id \
			or not inventory.get("files") is Dictionary or inventory.files.get(pin.file) != pin.sha256:
		return _refuse("Scene inventory differs from its sidecar")
	var raw := FileAccess.get_file_as_bytes(folder.path_join(side.glb))
	var sha := Bundle._digest(raw)
	if inventory.files.get(side.glb) != sha or not Bundle._same_revision(raw, pin):
		return _refuse("The scene GLB and sidecar belong to different revisions")
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	if doc.append_from_buffer(raw, folder, state, Bundle.FORCE_DISABLE_MESH_COMPRESSION) != OK:
		return _refuse("Godot could not parse the scene GLB")
	var model: Dictionary = state.json
	var nodes = model.get("nodes", [])
	if not nodes is Array or model.has("animations") or not model.get("meshes") is Array:
		return _refuse("Expected a full-detail scene at rest")
	var keys := {}
	for asset in side.assets:
		if not asset is Dictionary or typeof(asset.get("asset")) != TYPE_STRING or not valid.search(asset.asset):
			return _refuse("Invalid asset in the scene")
	for p in side.placements:
		if not p is Dictionary or typeof(p.get("key")) != TYPE_STRING or not valid.search(p.key) or keys.has(p.key.to_lower()):
			return _refuse("Missing or duplicate placement key")
		keys[p.key.to_lower()] = true
		if not Nodes._index(p.get("node"), nodes.size()) or not Nodes._index(p.get("asset"), side.assets.size()) \
				or nodes[int(p.node)].get("name") != p.key:
			return _refuse("A placement does not identify its original root")
	# Godot uniquifies glTF names across the file. Only siblings need distinct
	# names here. Restore the local socket and joint paths before materialising
	# the scene, or moving one copy in the list could rename every other one.
	var bones := {}
	for skin in model.get("skins", []):
		for joint in skin.joints:
			bones[int(joint)] = true
	var parsed := state.get_nodes()
	for i in nodes.size():
		if not bones.has(i) and nodes[i].has("name"):
			parsed[i].resource_name = String(nodes[i].name).validate_node_name()
	var root := doc.generate_scene(state) as Node3D
	if not root or root.get_child_count() != side.placements.size():
		return _refuse("Unexpected placement count", root)
	root.name = id
	Bundle._skinned_meshes(root)
	var error := Nodes.link(root, state, side)
	if error:
		return _refuse(error, root)
	var placed := []
	for p in side.placements:
		placed.append(p.key)
	Bundle._surface_materials(root, state)
	for item in Bundle._meshes(root):
		_remember_surfaces(item.mesh)
	root.set_meta("greenware_scene", side)
	root.set_meta("greenware_order", placed)
	Bundle.loaded.append({"file": side.glb, "sha256": sha, "bytes": raw.size()})
	return root


static func _number(value) -> bool:
	return typeof(value) in [TYPE_FLOAT, TYPE_INT] and is_finite(value) and absf(value) <= 3.4028234663852886e38


static func _triple(value, colour: bool) -> bool:
	if not value is Array or value.size() != 3:
		return false
	for channel in value:
		if not _number(channel) or (colour and (channel < 0. or channel > 1.)):
			return false
	return true


static func _rgb(value: Array) -> Color:
	return Color(value[0], value[1], value[2]).linear_to_srgb()


## Return a detached, optional world and sun. It is up to the project to add
## it to an empty scene, copy selected settings or free it.
static func scene_environment(placed: Node3D) -> WorldEnvironment:
	if not placed or not placed.has_meta("greenware_scene"):
		push_error("Give scene_environment the root returned by import_scene.")
		return null
	var side: Dictionary = placed.get_meta("greenware_scene")
	if not side.has("environment"):
		return null
	var settings = side.environment
	if not settings is Dictionary or not _triple(settings.get("sky"), true) \
			or not _triple(settings.get("sun_color"), true) or not _triple(settings.get("sun"), false) \
			or not _number(settings.get("sun_strength")) or settings.sun_strength < 0.:
		push_error("Invalid scene sky or sun. Rebuild the original scene.")
		return null
	var toward := Vector3(settings.sun[0], settings.sun[2], -settings.sun[1])
	if absf(toward.length() - 1.) > .0000011:
		push_error("Invalid scene sun direction. Rebuild the original scene.")
		return null
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = _rgb(settings.sky)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = env.background_color
	env.ambient_light_energy = .45
	if settings.has("fog") or settings.has("fog_distance"):
		if not _triple(settings.get("fog"), true) or not _number(settings.get("fog_distance")) \
				or settings.fog_distance <= 0. or not _number(1. / settings.fog_distance) \
				or not _number(1.69773235 * settings.fog_distance):
			push_error("Invalid scene fog. Rebuild the original scene.")
			return null
		env.fog_enabled = true
		env.fog_light_color = _rgb(settings.fog)
		# Smoothstep depth fog starts gently, like three.js FogExp2. At
		# fog_distance both obscure 1 - exp(-1) of the distant colour.
		env.fog_mode = Environment.FOG_MODE_DEPTH
		env.fog_depth_begin = 0.
		env.fog_depth_end = 1.69773235 * settings.fog_distance
		env.fog_depth_curve = 1.
		env.fog_density = 1.
		env.fog_sky_affect = 0.
	var world := WorldEnvironment.new()
	world.name = "Daylight"
	world.environment = env
	var sun := DirectionalLight3D.new()
	sun.name = "Sun"
	sun.light_color = _rgb(settings.sun_color)
	sun.light_energy = settings.sun_strength
	sun.basis = Basis.looking_at(-toward, Vector3.UP if absf(toward.y) < .99 else Vector3.BACK)
	world.add_child(sun)
	return world


## Call after parenting the imported root and before saving the project.
## Leave any project-owned children attached to placements alone.
static func own_scene(placed: Node3D, owner: Node) -> bool:
	if not owner or not placed or not placed.has_meta("greenware_scene") or not owner.is_ancestor_of(placed):
		push_error("Attach the imported scene below its project owner before calling own_scene.")
		return false
	placed.owner = owner
	for child in placed.get_children():
		if child.has_meta("greenware_placement"):
			Nodes.own(child, owner)
	return true


static func _cancel(next: Node3D, why: String) -> bool:
	next.free()
	push_error("Greenware left the placed scene unchanged. " + why)
	return false


## Keep the bindings independently of the live mesh. A shallow duplicate
## snapshots the material properties but shares any embedded textures.
static func _geometry_hash(mesh: Mesh) -> String:
	var digest := HashingContext.new()
	digest.start(HashingContext.HASH_SHA256)
	for i in mesh.get_surface_count():
		digest.update(var_to_bytes(mesh.surface_get_arrays(i)))
	return digest.finish().hex_encode()


static func _remember_surfaces(mesh: Mesh) -> void:
	if mesh.has_meta("greenware_bindings"):
		return
	var bindings := []
	var originals := []
	for i in mesh.get_surface_count():
		var material := mesh.surface_get_material(i)
		bindings.append(material)
		originals.append(material.duplicate() if material else null)
	mesh.set_meta("greenware_bindings", bindings)
	mesh.set_meta("greenware_originals", originals)
	mesh.set_meta("greenware_geometry", _geometry_hash(mesh))


static func _unchanged(mesh: Mesh) -> bool:
	var bindings: Array = mesh.get_meta("greenware_bindings", [])
	var originals: Array = mesh.get_meta("greenware_originals", [])
	if mesh.get_surface_count() != bindings.size() or bindings.size() != originals.size():
		return false
	for i in bindings.size():
		var live := mesh.surface_get_material(i)
		if live != bindings[i]:
			return false
		if live == null:
			continue
		for property in live.get_property_list():
			var key = property.name
			if property.usage & PROPERTY_USAGE_STORAGE and key not in ["resource_scene_unique_id", "resource_path"]:
				if live.get(key) != originals[i].get(key):
					return false
	return true


static func _names(mesh: Mesh) -> Array:
	var names := []
	for i in mesh.get_surface_count():
		var material := mesh.surface_get_material(i)
		names.append(material.resource_name if material else "")
	return names


## Reconcile placements by key. Only imported geometry and an untouched
## placement transform are updated. Removal is an explicit project decision.
static func update_scene(placed: Node3D, folder: String) -> bool:
	if not placed or not placed.has_meta("greenware_scene"):
		push_error("Give update_scene the root returned by import_scene.")
		return false
	var next := import_scene(folder)
	if not next:
		return false
	var old_side: Dictionary = placed.get_meta("greenware_scene")
	var new_side: Dictionary = next.get_meta("greenware_scene")
	if old_side.get("scene") != new_side.scene:
		return _cancel(next, "Choose a revision of the same scene.")
	var prior := {}
	for key in placed.get_meta("greenware_order"):
		prior[key] = true
	var order: Array = next.get_meta("greenware_order")
	var coming := {}
	for key in order:
		coming[key] = true
	var owned := {}
	for child in placed.get_children():
		if not child.has_meta("greenware_placement"):
			continue
		var meta: Dictionary = child.get_meta("greenware_placement")
		var key = meta.get("key")
		if not child is Node3D or key not in prior or owned.has(key):
			return _cancel(next, "Restore one original root per key under the placed scene.")
		if key not in coming:
			return _cancel(next, "Move %s outside the imported root before removing it." % key)
		owned[key] = child
	var changes := []
	var additions := []
	var checked := {}
	for key in order:
		var revision := next.get_node(NodePath(key)) as Node3D
		if not owned.has(key):
			if key in prior or placed.has_node(NodePath(key)):
				return _cancel(next, "Restore the original placement or free the name %s." % key)
			additions.append(revision)
			continue
		var current: Node3D = owned[key]
		var original: Dictionary = current.get_meta("greenware_placement")
		if original.get("asset") != revision.get_meta("greenware_placement").asset:
			return _cancel(next, "Use a fresh key when changing the asset at %s." % key)
		var members := Nodes.members(current)
		var replacements := Nodes.members(revision)
		var layout: Dictionary = revision.get_meta("greenware_placement").layout
		if members.is_empty() or members.size() != replacements.size() or original.get("layout", layout) != layout:
			return _cancel(next, "The parts, attachments or skeleton at %s changed. Keep this placement separately and use a fresh key." % key)
		for path in members:
			if not replacements.has(path):
				return _cancel(next, "Restore the original hierarchy at %s or place it separately." % key)
			var n: Node3D = members[path]
			var incoming: Node3D = replacements[path]
			var tag: Dictionary = n.get_meta("greenware_member", original)
			var overrides := {}
			if n is MeshInstance3D:
				if not incoming is MeshInstance3D or n.mesh == null or n.mesh != tag.get("geometry"):
					return _cancel(next, "Restore the imported mesh for %s or keep that placement separately." % key)
				if not checked.has(n.mesh):
					if n.mesh.get_meta("greenware_geometry", "") != _geometry_hash(n.mesh):
						return _cancel(next, "Geometry on %s was edited. Keep a separate copy or restore the imported mesh." % key)
					if not _unchanged(n.mesh):
						return _cancel(next, "The shared surface on %s was edited. Keep a separate copy or use a surface override and restore the original mesh." % key)
					checked[n.mesh] = true
				var materials := _names(n.mesh)
				var names := _names(incoming.mesh)
				for i in n.get_surface_override_material_count():
					var mat: Material = n.get_surface_override_material(i)
					if mat == null:
						continue
					if i >= materials.size() or not materials[i] or materials.count(materials[i]) != 1 or names.count(materials[i]) != 1:
						return _cancel(next, "Resolve the missing or ambiguous material on %s before updating." % key)
					overrides[names.find(materials[i])] = mat
			var base: Transform3D = tag.base
			var frame := n.transform
			if frame == base:
				frame = incoming.transform
			elif path != "." and incoming.transform != base:
				# A hinge's rest pivot can move as the design changes. Carry
				# the game's local motion to that pivot, including on a slider.
				frame = incoming.transform * base.affine_inverse() * frame
			changes.append([n, incoming, overrides, frame])
	# Every key and override has a home before changing any existing node.
	for change in changes:
		var current: Node3D = change[0]
		var revision: Node3D = change[1]
		if current is MeshInstance3D:
			for i in current.get_surface_override_material_count():
				current.set_surface_override_material(i, null)
			current.mesh = revision.mesh
			current.set_meta("greenware_mesh", revision.get_meta("greenware_mesh"))
			for idx in change[2]:
				current.set_surface_override_material(idx, change[2][idx])
		current.transform = change[3]
		current.set_meta("greenware_member", revision.get_meta("greenware_member"))
		if revision.has_meta("greenware_placement"):
			current.set_meta("greenware_placement", revision.get_meta("greenware_placement"))
	for added in additions:
		next.remove_child(added)
		placed.add_child(added)
		Nodes.own(added, placed.owner if placed.owner != null else placed)
	placed.set_meta("greenware_order", order)
	placed.set_meta("greenware_scene", new_side)
	next.free()
	return true
