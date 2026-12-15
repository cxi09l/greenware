@tool
extends RefCounted
## Map the document's placement roots to live Godot nodes. Godot moves the separate
## skinned meshes under Skeleton3D and replaces the importer's mesh nodes, so neither
## child order nor get_scene_node(mesh_number) identifies the finished meshes.

const Bundle = preload("greenware_bundle.gd")


static func _index(value, count: int) -> bool:
	return typeof(value) in [TYPE_INT, TYPE_FLOAT] and value >= 0 and value < count and int(value) == value


## Include the skeleton, moving parts, sockets and (separate in glTF) body and clothing.
static func _expect(p: Dictionary, nodes: Array, used: Dictionary) -> Dictionary:
	var pending := [p.node]
	var slots := {}
	var meshes := {}
	if p.has("mesh_node"):
		pending.append(p.mesh_node)
	if not p.get("slots", {}) is Dictionary:
		return {}
	for name in p.get("slots", {}):
		var number = p.slots[name]
		if not _index(number, nodes.size()) or slots.has(int(number)):
			return {}
		pending.append(number)
		slots[int(number)] = name
	while not pending.is_empty():
		var number = pending.pop_back()
		if not _index(number, nodes.size()) or used.has(int(number)):
			return {}
		var i := int(number)
		used[i] = true
		var n: Dictionary = nodes[i]
		if n.has("mesh"):
			var id := int(n.mesh)
			if meshes.has(id) or id != n.mesh:
				return {}
			var slot: String = slots.get(i, "")
			if not slot.is_empty():
				var prefix := "slot." if slot.to_lower() == "mesh" else ""
				if n.get("name") != p.key + "." + prefix + slot:
					return {}
			var skinned: bool = slots.has(i) or p.get("mesh_node", -1) == i
			if n.has("skin") != skinned:
				return {}
			meshes[id] = {"node": i, "mesh": id, "slot": slot, "skinned": skinned}
		elif slots.has(i) or p.get("mesh_node", -1) == i:
			return {}
		pending.append_array(n.get("children", []))
	return meshes


static func _binding(node: Node3D) -> Array:
	var info := [node.get_class()]
	if node is Skeleton3D:
		for i in node.get_bone_count():
			info.append([node.get_bone_name(i), node.get_bone_parent(i), node.get_bone_rest(i)])
	elif node is BoneAttachment3D:
		info.append([node.bone_name, node.get_use_external_skeleton()])
	elif node is MeshInstance3D:
		info.append(node.get_meta("greenware_mesh", {}).get("slot", ""))
		if node.skin:
			if not node.get_parent() is Skeleton3D or node.get_node_or_null(node.skeleton) != node.get_parent():
				return []
			for i in node.skin.get_bind_count():
				info.append([node.skin.get_bind_name(i), node.skin.get_bind_bone(i), node.skin.get_bind_pose(i)])
	return info


static func attach(root: Node3D, p: Dictionary, asset: String, expected: Dictionary, indices: Dictionary) -> bool:
	var item := root.get_node_or_null(NodePath(p.key)) as Node3D
	if not item or item.get_parent() != root or String(item.name) != p.key or expected.is_empty():
		return false
	var skeletons := item.find_children("*", "Skeleton3D", true, false)
	var rigged: bool = p.has("mesh_node") or p.has("slots")
	if skeletons.size() != int(rigged):
		return false
	for mi in Bundle._meshes(item):
		var index: int = indices.get(mi.mesh, -1)
		if not expected.has(index):
			return false
		var entry: Dictionary = expected[index]
		if (mi.skin != null) != entry.skinned or (mi == item) != (entry.node == p.node):
			return false
		if entry.skinned and (not rigged or mi.get_parent() != skeletons[0]):
			return false
		mi.set_meta("greenware_mesh", entry)
		if not entry.slot.is_empty():
			mi.set_meta("greenware_swap_slot", entry.slot)
		expected.erase(index)
	if not expected.is_empty():
		return false
	var layout := {}
	for n in [item] + item.find_children("*", "Node3D", true, false):
		var path := String(item.get_path_to(n))
		var binding := _binding(n)
		if binding.is_empty():
			return false
		layout[path] = binding
		var tag := {"key": p.key, "path": path, "base": n.transform}
		if n is MeshInstance3D:
			tag.geometry = n.mesh
		n.set_meta("greenware_member", tag)
		n.owner = root
	item.set_meta("greenware_placement", {"key": p.key, "node": int(p.node), "asset": asset, "layout": layout})
	return true


static func link(root: Node3D, state: GLTFState, side: Dictionary) -> String:
	var indices := {}
	for mesh in state.get_meshes():
		var resource: Mesh = mesh.mesh.get_mesh()
		if not resource or indices.has(resource):
			return "Ambiguous GLB mesh"
		indices[resource] = indices.size()
	var nodes: Array = state.json.nodes
	var used := {}
	var groups := {}
	var owners := {}
	for p in side.placements:
		var expected := _expect(p, nodes, used)
		var a := int(p.asset)
		var numbers := expected.keys()
		numbers.sort()
		if groups.get(a, numbers) != numbers:
			return "Copies of %s disagree about their meshes" % p.key
		groups[a] = numbers
		for number in numbers:
			if owners.get(number, a) != a:
				return "Mesh shared by distinct assets at %s" % p.key
			owners[number] = a
		if not attach(root, p, side.assets[a].asset, expected, indices):
			return "Godot did not preserve the meshes and skeleton at %s" % p.key
	var next := 0
	for a in side.assets.size():
		if not groups.has(a):
			return "Unplaced asset"
		for index in groups[a]:
			if index != next:
				return "Mesh outside its asset"
			next += 1
	if used.size() != nodes.size() or next != indices.size():
		return "Unexpected scene nodes or meshes"
	return ""


## Resolve original members after a project rename. Ignore project children.
## A missing or reparented member, a changed rest frame or an altered skin
## requires a fresh placement. Animation poses do not change a rest frame.
static func members(item: Node3D) -> Dictionary:
	var meta: Dictionary = item.get_meta("greenware_placement")
	var result := {}
	if not meta.has("layout"):
		# A static placement from before the importer recorded descendants.
		if item is MeshInstance3D and item.mesh == meta.get("geometry") and meta.has("base"):
			result["."] = item
		return result
	for n in [item] + item.find_children("*", "Node3D", true, false):
		var tag: Dictionary = n.get_meta("greenware_member", {})
		if tag.get("key") != meta.key:
			continue
		var path: String = tag.get("path", "")
		if not tag.has("base") or result.has(path) or not meta.layout.has(path) or meta.layout[path] != _binding(n):
			return {}
		if path != ".":
			var parent: String = path.get_base_dir()
			if n.get_parent() != result.get(parent if parent else "."):
				return {}
		elif item != n:
			return {}
		result[path] = n
	if result.size() != meta.layout.size():
		return {}
	return result


static func own(item: Node3D, owner: Node) -> void:
	item.owner = owner
	for child in item.find_children("*", "Node3D", true, false):
		if child.has_meta("greenware_member"):
			child.owner = owner
