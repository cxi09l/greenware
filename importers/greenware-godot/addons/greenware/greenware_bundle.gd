@tool
class_name GreenwareBundle
extends RefCounted
## Brings a Greenware bundle into Godot on Godot's own glTF importer (GLTFDocument).
## Godot's frame is glTF's: metres, Y up, the asset's front toward +Z. Every level becomes a node under one
## Node3D named after the asset. With far levels, every level's meshes get visibility ranges: each shows from
## where the level before it hands over to where it hands over, by the sidecar's pixel rule at VIEW.
## A moving part (a slide or a hinge) arrives as its own node, a child of its parent's, its origin at the
## joint, with the joint in its "greenware_joint" metadata: kind, the axis in the node's own frame, and the
## limits in the bundle's units (metres for a slide, degrees for a hinge, right-handed about the axis).
## A skinned asset (M0-20) arrives as Godot's glTF importer makes it: a Skeleton3D under the asset's root node,
## holding the skinned MeshInstance3D, and an AnimationPlayer beside it with the test clip, `test`, its tracks on
## the Skeleton3D's bones, so the level carries its own clip wherever it is placed.
## A project's own materials are bound by role (M1-12; see README.md): ROLES names them. They go on each mesh's own
## surfaces, so a material override on a placed copy stays the project's. The mesh's "greenware_slots" metadata holds,
## for each surface, the slot's name, the role name a project maps, the GLB's own plain material, and the material
## Greenware last put there.

const IMPORTER := "greenware-godot 0.0.0"
## EditorSceneFormatImporter.IMPORT_FORCE_DISABLE_MESH_COMPRESSION, written out so the importer also runs
## outside the editor. Godot otherwise stores positions, normals and UV sets in 16 bits, and Greenware's named
## values in UV2 would lose about 1e-5.
const FORCE_DISABLE_MESH_COMPRESSION := 64
## The view the pixel rule is turned into distances for: 1080 lines, a 60 degree vertical field of view.
const VIEW := {"lines": 1080, "fov_deg": 60.0}
## The project's materials by role, a GreenwareRoles resource.
const ROLES := "res://greenware_roles.tres"
## The GLB files the last import_bundle loaded: for each, its name, the SHA-256 and the byte length of the file
## Godot's glTF importer was handed, read just before it (the matrix's receipt reports them).
static var loaded: Array = []


## Where each level hands over to the next, in metres: where its detail draws the sidecar's pixels at VIEW.
static func switch_distances(sidecar: Dictionary) -> Array:
	var focal: float = VIEW["lines"] / 2.0 / tan(deg_to_rad(VIEW["fov_deg"] / 2.0))
	var px: float = sidecar["switch"]["detail_px"]
	var levels: Array = sidecar["levels"]
	var out := []
	for i in levels.size() - 1:
		out.append(float(levels[i]["detail_m"]) * focal / px)
	return out


static func _digest(raw: PackedByteArray) -> String:
	var hashing := HashingContext.new()
	hashing.start(HashingContext.HASH_SHA256)
	hashing.update(raw)
	return hashing.finish().hex_encode()


static func read_sidecar(bundle_dir: String, pin = null) -> Dictionary:
	var names := []
	for f in DirAccess.get_files_at(bundle_dir):
		if f.ends_with(".gw.json"):
			names.append(f)
	if names.size() != 1:
		push_error("expected one sidecar in " + bundle_dir)
		return {}
	var raw := FileAccess.get_file_as_bytes(bundle_dir.path_join(names[0]))
	if pin is Dictionary:
		pin.file = names[0]
		pin.sha256 = _digest(raw)
	var value = JSON.parse_string(raw.get_string_from_utf8())
	return value if value is Dictionary else {}


static func _revision_index(folder: String, side: Dictionary, pin: Dictionary, previous: Node3D) -> Dictionary:
	var asset = side.get("asset")
	var valid := RegEx.create_from_string("^[A-Za-z][A-Za-z0-9_-]{0,63}$")
	if side.get("greenware") != "sidecar-1" or typeof(asset) != TYPE_STRING or not valid.search(asset) \
			or pin.file != asset + ".gw.json" or side.get("files") != asset + ".files.json":
		return {}
	if previous != null and asset != previous.get_meta("greenware_sidecar", {}).get("asset"):
		return {}
	if not FileAccess.file_exists(folder.path_join(side.files)):
		return {}
	var inventory = JSON.parse_string(FileAccess.get_file_as_string(folder.path_join(side.files)))
	if not inventory is Dictionary or inventory.get("greenware") != "files-1" or inventory.get("asset") != asset:
		return {}
	var index = inventory.get("files")
	if not index is Dictionary or index.get(pin.file) != pin.sha256:
		return {}
	if not side.levels is Array or side.levels.is_empty():
		return {}
	for i in side.levels.size():
		var name = asset + ("." + str(i) if i else "") + ".glb"
		if not side.levels[i] is Dictionary or side.levels[i].get("file") != name or not index.has(name):
			return {}
	return index


static func _same_revision(raw: PackedByteArray, pin: Dictionary) -> bool:
	if raw.size() < 20 or raw.decode_u32(0) != 0x46546c67 or raw.decode_u32(4) != 2 \
			or raw.decode_u32(8) != raw.size() or raw.decode_u32(16) != 0x4e4f534a:
		return false
	var end := 20 + raw.decode_u32(12)
	if end + 8 > raw.size() or raw.decode_u32(end + 4) != 0x004e4942 \
			or end + 8 + raw.decode_u32(end) != raw.size():
		return false
	var doc = JSON.parse_string(raw.slice(20, end).get_string_from_utf8())
	if not doc is Dictionary or not doc.get("asset") is Dictionary:
		return false
	var extras = doc.asset.get("extras")
	if not extras is Dictionary or not extras.get("greenware") is Dictionary:
		return false
	var link: Dictionary = extras.greenware
	if link.get("sidecar") != pin.file or link.get("sha256") != pin.sha256:
		return false
	for key in ["images", "buffers"]:
		var items = doc.get(key, [])
		if not items is Array:
			return false
		for item in items:
			if not item is Dictionary or item.has("uri"):
				return false
	return true


static func _value_error(sidecar: Dictionary) -> String:
	var fields = sidecar.get("values", {})
	if not fields is Dictionary:
		return "BAD_BUNDLE: values must be a dictionary. Rebuild from the original program."
	var last := 3
	for b in sidecar.get("behaviours", []):
		if b is Dictionary and b.get("name") == "level_slide":
			last = 4
	var used := {}
	for key in fields:
		var row = fields[key]
		var slot = row.get("set") if row is Dictionary else null
		var ch = row.get("channel") if row is Dictionary else null
		var lane := "%s:%s" % [slot, ch]
		if (not (slot is float or slot is int) or int(slot) != slot or slot < 1 or slot > last
				or ch not in ["x", "y"] or used.has(lane)):
			return "BAD_BUNDLE: no usable value channel for %s. Rebuild from the original program." % key
		used[lane] = true
	return ""


## A preview can be renamed. Check its own marker before reading any geometry.
static func _failed_build(sidecar: Dictionary) -> String:
	if not sidecar.has("failed"):
		return ""
	var rows = sidecar["failed"]
	var damaged := "BAD_BUNDLE: damaged failed-build marker. Rebuild from the original program."
	if not rows is Array or rows.is_empty():
		return damaged
	var messages := PackedStringArray()
	for row in rows:
		if not row is Dictionary or not row.get("target") is String or row["target"].is_empty():
			return damaged
		if not row.get("message") is String or row["message"].is_empty():
			return damaged
		messages.append(row["message"])
	return ("FAILED_BUNDLE: %s is what a build drew when it missed its targets: %s. " % [
		sidecar.get("asset", "this bundle"), "; ".join(messages)] +
		"Review with picture or measure, then build again after fixing the targets.")


## One level: the GLB's root node (a mesh, or a plain node when every part moves) with its moving parts'
## nodes under it, as Godot's glTF importer makes them.
static func _level_node(path: String, node_name: String, joints: Array, attachments: Array,
		slots: Array, inventory: Dictionary, pin: Dictionary, far: bool, reads: Array) -> Node3D:
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	var raw := FileAccess.get_file_as_bytes(path)
	if raw.is_empty():
		return null
	var digest := _digest(raw)
	if inventory.get(path.get_file()) != digest or not _same_revision(raw, pin):
		push_error("BAD_BUNDLE: %s is from a different revision. Rebuild the asset." % path.get_file())
		return null
	reads.append({"file": path.get_file(), "sha256": digest, "bytes": raw.size()})
	var err := doc.append_from_buffer(raw, path.get_base_dir(), state, FORCE_DISABLE_MESH_COMPRESSION)
	if err != OK:
		push_error("glTF import failed: %s (%d)" % [path, err])
		return null
	var scene := doc.generate_scene(state)
	if far:
		var names: Array = state.json["nodes"].map(func(n): return n.get("name"))
		slots = slots.filter(func(s): return names.has(s["node"]))
	var player: AnimationPlayer = null
	var nodes := []
	var swaps := []  # each swap slot's skinned mesh, a root of the glTF scene beside the asset's (M1-51)
	for s in slots:
		var found := scene.find_child(String(s["node"]), true, false)
		if found != null:
			found.get_parent().remove_child(found)
			swaps.append(found)
	for child in scene.get_children():
		if child is AnimationPlayer and player == null:
			player = child
		else:
			nodes.append(child)
	if swaps.size() != slots.size():
		push_error("%s: found %d of its %d swap slots" % [path, swaps.size(), slots.size()])
	if nodes.size() != 1 or swaps.size() != slots.size():
		push_error("%s: the glTF scene holds %s" % [path, str(nodes.map(func(n): return "%s (%s)" % [n.name, n.get_class()]))])
		for swap in swaps:
			swap.free()
		push_error("%s: expected one root node" % path)
		scene.free()
		return null
	var top: Node3D = nodes[0]
	var glb_name := String(top.name)
	scene.remove_child(top)
	if player != null:
		scene.remove_child(player)
	scene.free()
	if not swaps.is_empty() and not _add_swap_slots(top, swaps):
		push_error("%s: its swap slots could not be placed on the skeleton" % path)
		top.free()
		return null
	_skinned_meshes(top)
	_surface_materials(top, state)
	_add_slots(top, state.json.get("materials", []))
	top.name = node_name
	if player != null:
		_reroot(player, glb_name)
		top.add_child(player)
		player.root_node = NodePath("..")
	var joint_paths := {}
	for j in joints:
		var node: Node3D = top.find_child(j["node"], true, false)
		if node == null:
			push_error("%s has no node %s" % [path, j["node"]])
			return null
		var a: Array = j["axis"]  # the program's frame (Z up) into glTF's (Y up), which is Godot's
		joint_paths[j["key"]] = top.get_path_to(node)
		node.set_meta("greenware_joint_key", j["key"])
		node.set_meta("greenware_joint_rest", node.transform)
		node.set_meta("greenware_joint", {"kind": j["kind"], "axis": [a[0], a[2], -a[1]], "limits": j["limits"]})
	if not joint_paths.is_empty():
		top.set_meta("greenware_joint_paths", joint_paths)
	for a in attachments:
		var empty: Node3D = top.find_child(a["node"], true, false)
		if empty == null or empty.get_child_count() > 0:
			push_error("%s has no empty node %s" % [path, a["node"]])
			return null
		# The glTF importer makes a plain Node3D; an attachment point is a Marker3D in its place.
		var marker := Marker3D.new()
		marker.transform = empty.transform
		marker.gizmo_extents = 0.05
		marker.set_meta("greenware_attachment", {"name": a["name"], "role": a["role"], "part": a["part"]})
		var parent := empty.get_parent()
		if parent is BoneAttachment3D:
			var skeleton: Skeleton3D = parent.get_parent()
			parent.transform = skeleton.get_bone_global_rest(skeleton.find_bone(parent.bone_name))
		var index := empty.get_index()
		parent.remove_child(empty)
		empty.free()
		parent.add_child(marker)
		parent.move_child(marker, index)
		marker.name = a["node"]
	return top


## Each swap slot (M1-51) becomes a child of the level's one Skeleton3D, beside the asset's own skinned mesh, so
## it deforms with it and moves with the placed asset; it keeps its slot's name and carries the meta
## greenware_swap_slot. Show or hide it with its `visible`.
## The first level's animation drives the entire character. Retain each mesh's
## bind poses and refer to the same skeleton with a relative path when packed.
static func _share_rig(first: Node3D, far: Node3D) -> bool:
	var near_rigs := first.find_children("*", "Skeleton3D", true, false)
	var far_rigs := far.find_children("*", "Skeleton3D", true, false)
	if near_rigs.size() != 1 or far_rigs.size() != 1:
		return false
	var master: Skeleton3D = near_rigs[0]
	var other: Skeleton3D = far_rigs[0]
	if master.get_bone_count() != other.get_bone_count():
		return false
	for bone in master.get_bone_count():
		if master.get_bone_name(bone) != other.get_bone_name(bone) or master.get_bone_parent(bone) != other.get_bone_parent(bone) or not master.get_bone_rest(bone).is_equal_approx(other.get_bone_rest(bone)):
			return false
	var meshes := other.find_children("*", "MeshInstance3D", true, false)
	if meshes.is_empty():
		return false
	for mi in meshes:
		if mi.skin == null or mi.get_parent() != other:
			return false
		mi.reparent(far, false)
		mi.skeleton = mi.get_path_to(master)
	for player in far.find_children("*", "AnimationPlayer", true, false):
		player.free()
	other.free()
	return true


static func _add_swap_slots(top: Node3D, swaps: Array) -> bool:
	var skeletons := top.find_children("*", "Skeleton3D", true, false)
	if skeletons.size() != 1:
		for swap in swaps:
			swap.free()
		return false
	var skeleton: Skeleton3D = skeletons[0]
	for swap in swaps:
		var keep := String(swap.name)
		swap.transform = Transform3D.IDENTITY  # a skinned mesh's own place is the skeleton's (the GLB gives none)
		skeleton.add_child(swap)
		swap.name = keep
		swap.set_meta("greenware_swap_slot", keep)
	return true


## Godot's glTF importer leaves a skinned mesh an ImporterMeshInstance3D: each becomes a MeshInstance3D with the
## same mesh, skin and place, skinned by the Skeleton3D it sits under.
static func _skinned_meshes(top: Node) -> void:
	for imi in top.find_children("*", "ImporterMeshInstance3D", true, false):
		var m := MeshInstance3D.new()
		m.mesh = imi.mesh.get_mesh()
		m.skin = imi.skin
		m.transform = imi.transform
		if imi.has_meta("greenware_swap_slot"):
			m.set_meta("greenware_swap_slot", imi.get_meta("greenware_swap_slot"))
		var parent: Node = imi.get_parent()
		var index: int = imi.get_index()
		var keep := String(imi.name)
		parent.remove_child(imi)
		imi.free()
		parent.add_child(m)
		parent.move_child(m, index)
		m.name = keep
		if parent is Skeleton3D:
			m.skeleton = NodePath("..")


static func _meshes(top: Node) -> Array:
	var meshes := top.find_children("*", "MeshInstance3D", true, false)
	if top is MeshInstance3D:
		meshes.append(top)
	return meshes


## BaseMaterial3D's ao_light_affect controls direct light. glTF strength
## instead blends the red channel toward white before indirect lighting.
## Work only on fresh GLTFDocument materials, before project binding.
static func _occlusion(state: GLTFState) -> void:
	var materials := state.get_materials()
	var rows: Array = state.json.get("materials", [])
	var cache := {}
	for i in mini(materials.size(), rows.size()):
		var strength := float(rows[i].get("occlusionTexture", {}).get("strength", 1.0))
		var m := materials[i] as StandardMaterial3D
		if strength == 1.0 or m == null or not m.ao_enabled or m.ao_texture == null:
			continue
		var source := m.ao_texture
		var key := [source, strength]
		if not cache.has(key):
			# Copy just the AO channel. The original may also supply the two
			# roughness and metallic channels or another slot's unscaled AO.
			var original := source.get_image()
			if original == null or original.is_compressed():
				push_warning("Cannot apply glTF occlusion strength on an unreadable texture.")
				continue
			# A headless reader may return the texture's own Image here.
			var img := original.duplicate() as Image
			img.clear_mipmaps()
			img.convert(Image.FORMAT_RGB8)
			img.convert(Image.FORMAT_RGBA8)
			var layer := Image.create_empty(img.get_width(), img.get_height(), false, Image.FORMAT_RGBA8)
			layer.fill(Color(1.0, 1.0, 1.0, 1.0 - strength))
			img.blend_rect(layer, Rect2i(Vector2i.ZERO, img.get_size()), Vector2i.ZERO)
			img.convert(Image.FORMAT_R8)
			cache[key] = ImageTexture.create_from_image(img)
		m.ao_texture = cache[key]


## glTF multiplies a material's base colour by COLOR_0. Godot 4.7's glTF importer turns that on for only some
## materials (on the hinged vane it left the painted part's material without it), so every material drawing a
## surface with vertex colours is set to use them. A surface without colours draws them as white in Godot, so a
## material it shares with a painted surface keeps its own colour there.
static func _surface_materials(top: Node, state: GLTFState) -> void:
	_occlusion(state)
	var seen := {}
	for mi in _meshes(top):
		var mesh: Mesh = mi.mesh
		if mesh == null:
			continue
		for s in mesh.get_surface_count():
			var mat := mesh.surface_get_material(s)
			if not mat is BaseMaterial3D:
				continue
			if mesh.surface_get_format(s) & Mesh.ARRAY_FORMAT_COLOR:
				mat.vertex_color_use_as_albedo = true
			# GLTFDocument reads Greenware's embedded PNGs with a mipmap
			# filter but no smaller images. Without them cut-out needles
			# break into dots. Do this once per texture, before role binding.
			for tex in [mat.albedo_texture, mat.metallic_texture, mat.roughness_texture,
					mat.normal_texture, mat.ao_texture]:
				if not tex is ImageTexture or seen.has(tex) or not tex.resource_path.is_empty():
					continue
				seen[tex] = true
				var image: Image = tex.get_image()
				if image != null and not image.has_mipmaps() and not image.is_compressed():
					if image.generate_mipmaps(tex == mat.normal_texture) == OK:
						tex.set_image(image)


## The name a project maps a role by: the role, and `<role>_TwoSided` where both faces are drawn. (The same names as
## importers/shared/greenware_roles.py.)
static func role_material_name(role: String, two_sided: bool) -> String:
	if two_sided:
		return role + "_TwoSided"
	var low := role.to_lower()
	return role + "_OneSided" if low.ends_with("_twosided") or low.ends_with("_onesided") else role


static func _add_slots(top: Node, gltf_materials: Array) -> void:
	var roles := {}
	for m in gltf_materials:
		roles[m["name"]] = role_material_name(m.get("extras", {}).get("greenware_role", m["name"]), m.get("doubleSided", false))
	for mi in _meshes(top):
		var slots := []
		for s in mi.mesh.get_surface_count():
			var mat: Material = mi.mesh.surface_get_material(s)
			var slot := mat.resource_name if mat != null else ""
			slots.append({"slot": slot, "role": roles.get(slot, slot), "plain": mat, "bound": mat})
		mi.mesh.set_meta("greenware_slots", slots)


## What the project maps, by role name: a material, or something else where its file is gone.
static func _roles() -> Dictionary:
	if not ResourceLoader.exists(ROLES):
		return {}
	# Outside the editor Godot refuses a resource that names a missing file; here only that role is lost.
	if not Engine.is_editor_hint():
		ResourceLoader.set_abort_on_missing_resources(false)
	var table := load(ROLES)
	if not Engine.is_editor_hint():
		ResourceLoader.set_abort_on_missing_resources(true)
	if table == null or not "materials" in table:
		push_error("greenware: %s is not a GreenwareRoles resource" % ROLES)
		return {}
	return table.materials


## The meshes of a placed asset that Greenware made.
# Another imported asset attached under a socket owns its own controls and paint.
static func _owned_by(asset: Node, node: Node) -> bool:
	while node and node != asset:
		if node.has_meta("greenware_sidecar"):
			return false
		node = node.get_parent()
	return node == asset


static func _slot_meshes(asset: Node) -> Array:
	return _meshes(asset).filter(func(mi):
		return mi.mesh != null and mi.mesh.has_meta("greenware_slots") and _owned_by(asset, mi))


## Bind the project's materials to an asset import_bundle gave. Call it again when ROLES changes. A role with no
## material keeps the asset's own plain one, and is in the list returned; a material the project put on a mesh itself
## stays. The binding is on the asset's meshes, so it is saved with the scene that holds them: an asset placed as an
## instance of its own scene, or whose meshes were saved to files of their own, is refused, with what to do, and
## nothing changes.
static func bind_roles(asset: Node3D) -> Array:
	var top := asset.owner if asset.owner != null else asset
	for mi in _slot_meshes(asset):
		var file: String = mi.mesh.resource_path.get_slice("::", 0)
		if file == "" or file == top.scene_file_path:
			continue
		if file.get_extension() in ["tscn", "scn"]:
			push_error("greenware: %s is an instance of %s, which holds its meshes, so a binding made here would not be saved: open %s, bind there and save it" % [asset.name, file, file])
		else:
			push_error("greenware: %s draws with meshes saved in files of their own, such as %s, which binding does not save: import its bundle again into the scene, which keeps the meshes in the scene, then bind and save it" % [asset.name, file])
		return asset.get_meta("greenware_unmapped", [])
	var table := _roles()
	var unmapped := {}
	for mi in _slot_meshes(asset):
		var slots: Array = mi.mesh.get_meta("greenware_slots")
		for s in mini(slots.size(), mi.mesh.get_surface_count()):
			var slot: Dictionary = slots[s]
			var now: Material = mi.mesh.surface_get_material(s)
			if now != null and now != slot["bound"]:
				continue
			var mine := table.get(slot["role"]) as Material
			if mine == null:
				unmapped[slot["role"]] = true
			slot["bound"] = mine if mine != null else slot["plain"]
			mi.mesh.surface_set_material(s, slot["bound"])
	var names := unmapped.keys()
	names.sort()
	asset.set_meta("greenware_unmapped", names)
	if not names.is_empty() and ResourceLoader.exists(ROLES):  # a project with no list is not using roles
		var said := names.map(func(n): return n + " (its material is missing)" if table.has(n) else n)
		print("greenware: %s: no material in %s for %s: the asset's own plain ones are kept" % [asset.name, ROLES, ", ".join(said)])
	return names


## Where a slot is, to find it again in the same asset imported again: its level, its moving part and its name.
static func _slot_place(mi: Node, slot: Dictionary) -> String:
	var joint := ""
	var n := mi
	while n != null and not n.has_meta("greenware_level"):
		if joint == "" and n.has_meta("greenware_joint"):
			joint = n.name
		n = n.get_parent()
	return JSON.stringify([n.get_meta("greenware_level") if n != null else "", joint,
			mi.get_meta("greenware_swap_slot", ""), mi.get_meta("greenware_damage", ""), slot["slot"]])


static func _clothing_level(node: Node) -> int:
	while node and not node.has_meta("greenware_level"):
		node = node.get_parent()
	return node.get_meta("greenware_level") if node else 0


static func set_slot_visible(asset: Node3D, slot: String, shown: bool) -> int:
	var changed := 0
	for mi in _slot_meshes(asset):
		if mi.has_meta("greenware_swap_slot") and mi.get_meta("greenware_swap_slot") == slot:
			mi.visible = shown
			changed += 1
	return changed


## Verify every piece before switching any level. Visibility ranges remain in charge of distance.
static func set_damage(asset: Node3D, state: String) -> bool:
	var states: Array = asset.get_meta("greenware_sidecar", {}).get("gameplay", {}).get("damage", [])
	var changes := {}
	var selected := false
	for top in asset.get_children():
		if not top.has_meta("greenware_level"):
			continue
		for spec in states:
			var piece := top.find_child(String(spec["node"]), true, false) as MeshInstance3D
			if not piece or not piece.mesh:
				push_error("Missing damage piece %s. Rebuild this asset." % spec["node"])
				return false
			changes[piece] = spec["name"]
			selected = selected or spec["name"] == state
	if not selected:
		push_error("Unknown damage state %s. Keep the previous placement and use a name from gameplay.damage." % state)
		return false
	for piece in changes:
		piece.set_meta("greenware_damage", changes[piece])
		piece.visible = changes[piece] == state
	asset.set_meta("greenware_damage_state", state)
	return true


static func _joint_spec(asset: Node3D, key: String) -> Dictionary:
	for joint in asset.get_meta("greenware_sidecar", {}).get("joints", []):
		if joint.key == key:
			return joint
	return {}


static func _joint_frames(asset: Node3D, joint: Dictionary, value: float) -> Dictionary:
	var key: String = joint.key
	var limits: Array = joint.limits
	if not is_finite(value) or value < limits[0] or value > limits[1]:
		var unit := "degrees" if joint.kind == "hinge" else "metres"
		push_error("Joint %s takes %s to %s %s. Keep the previous pose." % [key, limits[0], limits[1], unit])
		return {}
	var side: Dictionary = asset.get_meta("greenware_sidecar")
	var count: int = side.levels.size()
	var frames := {}
	var levels := {}
	var axis := _gl(joint.axis).normalized()
	for level in asset.get_children():
		if not level.has_meta("greenware_level"):
			continue
		var index: int = level.get_meta("greenware_level")
		var paths: Dictionary = level.get_meta("greenware_joint_paths", {})
		var node := level.get_node_or_null(paths.get(key, NodePath(""))) as Node3D
		var rest = node.get_meta("greenware_joint_rest", false) if node else null
		if index < 0 or index >= count or levels.has(index) or not node \
				or node.name != joint.node or node.get_meta("greenware_joint_key", "") != key \
				or not node.has_meta("greenware_joint") or not rest is Transform3D \
				or not rest.is_finite() or is_zero_approx(rest.basis.determinant()) \
				or not _owned_by(asset, node) \
				or (node.get_parent() != level if joint.parent == side.asset else node.get_parent().name != joint.parent):
			push_error("Missing or changed joint %s on level %s. Restore its original hierarchy." % [key, index])
			return {}
		for other in level.find_children("*", "Node3D", true, false):
			if other != node and other.get_meta("greenware_joint_key", "") == key and _owned_by(asset, other):
				push_error("Duplicate joint %s on level %s. Keep only the original." % [key, index])
				return {}
		levels[index] = true
		if joint.kind == "hinge":
			frames[node] = rest.rotated_local(axis, deg_to_rad(value))
		else:
			frames[node] = rest.translated_local(axis * value)
	if frames.is_empty() or frames.size() != count:
		push_error("Missing a far level. Reimport the complete asset before changing its pose.")
		return {}
	return frames


## Absolute angle in degrees or slide in metres, relative to the imported rest
## frame. Check every level before moving the visible mesh or level zero's sockets.
static func set_joint(asset: Node3D, key: String, value: float) -> bool:
	var joint := _joint_spec(asset, key)
	if joint.is_empty():
		push_error("Unknown joint %s. Use a key from this asset's joints." % key)
		return false
	var frames := _joint_frames(asset, joint, value)
	if frames.is_empty():
		return false
	for node in frames:
		node.transform = frames[node]
	var poses: Dictionary = asset.get_meta("greenware_pose", {}).duplicate()
	if value == 0.0:
		poses.erase(key)
	else:
		poses[key] = value
	asset.set_meta("greenware_pose", poses)
	return true


static func _keep_pose(previous: Node3D, asset: Node3D) -> bool:
	# Placements made before the controls shipped have no rest frames or paths.
	var managed := previous.has_meta("greenware_pose")
	for level in previous.get_children():
		if level.has_meta("greenware_joint_paths"):
			managed = true
	if not managed:
		return true
	var poses: Dictionary = previous.get_meta("greenware_pose", {})
	for joint in previous.get_meta("greenware_sidecar").get("joints", []):
		var frames := _joint_frames(previous, joint, poses.get(joint.key, 0.0))
		if frames.is_empty():
			return false
		for node in frames:
			if not node.transform.is_equal_approx(frames[node]):
				push_error("Joint %s has a manual pose. Keep this placement or use set_joint to choose its pose before revising." % joint.key)
				return false
	for key in poses:
		var a := _joint_spec(previous, key)
		var b := _joint_spec(asset, key)
		if a.is_empty() or b.is_empty() or a.kind != b.kind or a.parent != b.parent \
				or not _gl(a.axis).is_equal_approx(_gl(b.axis)):
			push_error("Joint %s changed. Keep the placement or reset the pose with set_joint before revising." % key)
			return false
		if not set_joint(asset, key, poses[key]):
			return false
	return true


## Index the slots of each independently placed asset. An ambiguous address has no unique owner.
static func _unique_slots(meshes: Array) -> Dictionary:
	var found := {}
	for mi in meshes:
		var slots: Array = mi.mesh.get_meta("greenware_slots")
		for s in mini(slots.size(), mi.mesh.get_surface_count()):
			var key := _slot_place(mi, slots[s])
			found[key] = [] if found.has(key) else [mi, s]
	return found


static func _keep_choices(previous: Node3D, asset: Node3D) -> bool:
	if not _keep_pose(previous, asset):
		return false
	var before := _slot_meshes(previous)
	var after := _slot_meshes(asset)
	var existing := _unique_slots(before)
	var incoming := _unique_slots(after)
	var visibility := {}
	for mi in before:
		if mi.has_meta("greenware_swap_slot"):
			visibility[[_clothing_level(mi), mi.get_meta("greenware_swap_slot")]] = mi.visible
		var slots: Array = mi.mesh.get_meta("greenware_slots")
		for s in mini(slots.size(), mi.mesh.get_surface_count()):
			var mat: Material = mi.get_active_material(s)
			var base: Material = slots[s]["bound"]
			var explicit: Material = mi.get_surface_override_material(s)
			if explicit != null and mi.material_override != null:
				push_error("The mesh material masks a surface override on %s. Keep the placement and import separately to transfer both choices." % slots[s].slot)
				return false
			if mat == null or (mat == base and explicit == null and mi.material_override == null):
				continue
			var key := _slot_place(mi, slots[s])
			var target: Array = incoming.get(key, [])
			if existing[key].is_empty() or target.is_empty():
				push_error("Material override on %s needs exactly one matching surface in both revisions. Keep the placement and import the new asset separately to transfer the override." % slots[s].slot)
				return false
			var mesh: MeshInstance3D = target[0]
			if mat is ShaderMaterial and mat.has_meta("greenware_behaviour"):
				var helper = load("res://addons/greenware/greenware_behaviour.gd")
				if helper == null:
					return false
				mat = helper.refresh(asset.get_meta("greenware_sidecar"), mesh.get_active_material(target[1]), mat, base)
				if mat == null:
					return false
			mesh.set_surface_override_material(target[1], mat)
	for mi in after:
		var clothing = mi.get_meta("greenware_swap_slot", "")
		if not clothing.is_empty():
			mi.visible = visibility.get([_clothing_level(mi), clothing], visibility.get([0, clothing], mi.visible))
	return true


## The glTF importer's clips name their tracks from the scene it made, starting at the GLB's root node; the
## player now sits in that node, so each track's path starts there instead.
static func _reroot(player: AnimationPlayer, glb_name: String) -> void:
	for lib_name in player.get_animation_library_list():
		var lib: AnimationLibrary = player.get_animation_library(lib_name)
		for anim_name in lib.get_animation_list():
			var anim: Animation = lib.get_animation(anim_name)
			for t in anim.get_track_count():
				var p: NodePath = anim.track_get_path(t)
				var names := []
				for i in p.get_name_count():
					names.append(String(p.get_name(i)))
				if names.size() > 1 and names[0] == glb_name:
					names.remove_at(0)
				var sub := String(p.get_concatenated_subnames())
				anim.track_set_path(t, NodePath("/".join(names) + (":" + sub if sub != "" else "")))


## A point or direction from the program's frame (Z up) into glTF's, which is Godot's (Y up).
static func _gl(v: Array) -> Vector3:
	return Vector3(v[0], v[2], -v[1])


## Collision and gameplay data (M0-19): a StaticBody3D named "collision" under the asset's node, with one
## CollisionShape3D per shape, named after its group. A box is a BoxShape3D turned with the group's first part;
## a capsule is a CapsuleShape3D along its own Y (Godot's height is the whole capsule: the sidecar's length
## between the sphere centres, plus twice the radius); a hull is a ConvexPolygonShape3D of its corners. Each
## shape carries its group's surface in "greenware_surface"; the asset's node carries the sidecar's gameplay data
## in "greenware_gameplay". A static body has no mass in Godot, so the mass is kept there as data.
static func _collision(sidecar: Dictionary, level: Node3D) -> StaticBody3D:
	var g: Dictionary = sidecar.get("gameplay", {})
	var shapes: Array = g.get("collision", [])
	if shapes.is_empty():
		return null
	var surface: Dictionary = g.get("surface", {})
	var body := StaticBody3D.new()
	body.name = "collision"
	var joints := {}
	for joint in level.find_children("*", "Node3D", true, false):
		if joint.has_meta("greenware_joint"):
			joints[String(joint.name)] = joint
	for s in shapes:
		var cs := CollisionShape3D.new()
		match s["shape"]:
			"box":
				var box := BoxShape3D.new()
				box.size = Vector3(s["size"][0], s["size"][1], s["size"][2])
				cs.shape = box
				var ax: Array = s["axes"]
				cs.transform = Transform3D(Basis(_gl(ax[0]), _gl(ax[1]), _gl(ax[2])).orthonormalized(),
						_gl(s["center"]))
			"capsule":
				var cap := CapsuleShape3D.new()
				cap.radius = s["radius"]
				cap.height = float(s["length"]) + 2.0 * float(s["radius"])
				var y := _gl(s["axis"]).normalized()
				var side := Vector3.RIGHT if absf(y.dot(Vector3.RIGHT)) < 0.9 else Vector3.BACK
				var x := side.cross(y).normalized()
				cs.shape = cap
				cs.transform = Transform3D(Basis(x, y, x.cross(y)), _gl(s["center"]))
			"hull":
				var hull := ConvexPolygonShape3D.new()
				var pts := PackedVector3Array()
				for p in s["points"]:
					pts.append(_gl(p))
				hull.points = pts
				cs.shape = hull
			_:
				push_error("greenware: collision shape %s is not one this importer knows" % s["shape"])
				body.free()
				return null
		cs.name = s["group"]
		if surface.has(s["group"]):
			cs.set_meta("greenware_surface", surface[s["group"]])
		if s.has("bone"):
			var skeletons := level.find_children("*", "Skeleton3D", true, false)
			if skeletons.size() != 1:
				cs.free()
				body.free()
				return null
			var skeleton: Skeleton3D = skeletons[0]
			var bone := skeleton.find_bone(s["bone"])
			if bone < 0:
				cs.free()
				body.free()
				return null
			var attachment := BoneAttachment3D.new()
			attachment.name = "Collision_" + String(s["group"])
			skeleton.add_child(attachment)
			attachment.bone_name = s["bone"]
			attachment.transform = skeleton.get_bone_global_rest(bone)
			cs.transform = attachment.transform.affine_inverse() * cs.transform
			var moving_body := AnimatableBody3D.new()
			moving_body.sync_to_physics = false
			attachment.add_child(moving_body)
			moving_body.add_child(cs)
		elif s.has("node"):
			var joint: Node3D = joints.get(s["node"])
			if joint == null:
				cs.free()
				body.free()
				push_error("greenware: missing collider joint %s" % s["node"])
				return null
			var rest := joint.transform
			var ancestor := joint.get_parent()
			while ancestor is Node3D:
				rest = ancestor.transform * rest
				ancestor = ancestor.get_parent()
			cs.transform = rest.affine_inverse() * cs.transform
			var moving_body := AnimatableBody3D.new()
			moving_body.sync_to_physics = false
			moving_body.name = "Collision_" + String(s["group"])
			joint.add_child(moving_body)
			moving_body.add_child(cs)
		else:
			body.add_child(cs)
	return body


## Every node under `node` belongs to `owner`, so a scene that holds the asset saves all of it.
static func _own(node: Node, owner: Node) -> void:
	node.owner = owner
	for child in node.get_children():
		_own(child, owner)


## The asset as one node, every level under it; or null, with the reason pushed as an error, when the
## bundle cannot be read whole. Every level is read before anything is returned, so a bundle missing a level
## adds nothing to a scene: a partial asset is never placed or saved. `previous` is the same asset as placed before:
## the materials the project put on it itself are put on the new one too.
static func import_bundle(bundle_dir: String, previous: Node3D = null) -> Node3D:
	loaded = []
	var pin := {}
	var sidecar := read_sidecar(bundle_dir, pin)
	var refusal := _failed_build(sidecar)
	if refusal.is_empty():
		refusal = _value_error(sidecar)
	if not refusal.is_empty():
		push_error(refusal)
		return null
	if sidecar.is_empty() or not sidecar.has("asset") or not sidecar.has("levels"):
		push_error("greenware: %s holds no readable sidecar; nothing was imported" % bundle_dir)
		return null
	var index := _revision_index(bundle_dir, sidecar, pin, previous)
	if index.is_empty():
		push_error("BAD_BUNDLE: keep the placement. Supply the inventory, sidecar and levels from one build of this asset.")
		return null
	# A later level can fail. Only publish a receipt for a complete import.
	var reads := []
	var levels: Array = sidecar["levels"]
	var tops: Array[Node3D] = []
	for i in levels.size():
		var file: String = levels[i]["file"]
		var node_name: String = sidecar["asset"] if i == 0 else "%s_L%d" % [sidecar["asset"], i]
		var top := _level_node(bundle_dir.path_join(file), node_name, sidecar.get("joints", []),
				sidecar.get("attachments", []) if i == 0 else [],  # attachment points are level 0's
				sidecar.get("slots", []), index, pin, i > 0, reads)
		if top == null:
			for made in tops:
				made.free()
			push_error("greenware: level %d, %s, could not be read; nothing was imported" % [i, file])
			return null
		tops.append(top)
	var body: StaticBody3D = null
	if not sidecar.get("gameplay", {}).get("collision", []).is_empty():
		body = _collision(sidecar, tops[0])
		if body == null:
			for made in tops:
				made.free()
			push_error("greenware: the collision shapes could not be made; nothing was imported")
			return null
	var root := Node3D.new()
	root.name = sidecar["asset"]
	root.set_meta("greenware_sidecar", sidecar)
	if not sidecar.get("joints", []).is_empty():
		root.set_meta("greenware_pose", {})
	var gameplay := {}
	for key in ["surface", "mass_kg", "project"]:
		if sidecar.get("gameplay", {}).has(key):
			gameplay[key] = sidecar["gameplay"][key]
	if not gameplay.is_empty():
		root.set_meta("greenware_gameplay", gameplay)
	var hand_over := switch_distances(sidecar)
	for i in tops.size():
		var top: Node3D = tops[i]
		top.set_meta("greenware_level", i)
		if hand_over.is_empty():
			top.visible = i == 0
		else:
			var begin: float = hand_over[i - 1] if i > 0 else 0.0
			var end: float = hand_over[i] if i < hand_over.size() else 0.0  # 0: shown however far
			top.set_meta("greenware_switch_m", [begin, end])
			var geometry: Array = top.find_children("*", "GeometryInstance3D", true, false)
			if top is GeometryInstance3D:
				geometry.append(top)
			for gi in geometry:
				gi.visibility_range_begin = begin
				gi.visibility_range_end = end
		root.add_child(top)
		if i > 0 and sidecar.has("skeleton") and not _share_rig(tops[0], top):
			push_error("BAD_BUNDLE: level %d cannot share the skeleton. Rebuild this asset." % i)
			root.free()
			for k in range(i + 1, tops.size()):
				tops[k].free()
			if body:
				body.free()
			return null
		_own(top, root)
	if body != null:
		root.add_child(body)
		_own(body, root)
	var states: Array = sidecar.get("gameplay", {}).get("damage", [])
	if not states.is_empty() or (previous and previous.has_meta("greenware_damage_state")):
		var selected: String = states[0]["name"] if not states.is_empty() else ""
		if previous:
			selected = previous.get_meta("greenware_damage_state", selected)
		if not set_damage(root, selected):
			root.free()
			return null
	bind_roles(root)
	if previous != null and not _keep_choices(previous, root):
		root.free()
		return null
	loaded = reads
	return root
