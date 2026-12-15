## Opt in for an unposed mesh in the asset's frame. A game with its own shader
## can include behaviours.gdshaderinc directly, leaving its materials untouched.
extends RefCounted

const LIBRARY = "res://addons/greenware/behaviours.gdshaderinc"


static func _field(side: Dictionary, name: String) -> String:
	var v = side["values"].get(name)
	if v == null:
		return "0.0"
	var sources := [["UV2.x", "UV2.y"], ["CUSTOM0.x", "CUSTOM0.y"], ["CUSTOM0.z", "CUSTOM0.w"],
					["CUSTOM1.x", "CUSTOM1.y"]]
	return sources[int(v["set"]) - 1][0 if v.channel == "x" else 1]


## One row per 256 parts. Red holds the anchor in metres and green the moving mask.
## Sampling by part number needs no extra value channel on the mesh.
static func _families(side: Dictionary) -> ImageTexture:
	var rows: Array = side.wind_anchors
	if rows.is_empty() or rows.size() != side.parts.size() or rows.size() > 256 * 4096:
		return null
	var image := Image.create(256, ceili(rows.size() / 256.0), false, Image.FORMAT_RGF)
	image.fill(Color(0, 0, 0))
	for i in rows.size():
		if rows[i] == null:
			continue
		if typeof(rows[i]) not in [TYPE_FLOAT, TYPE_INT] or not is_finite(rows[i]):
			return null
		image.set_pixel(i % 256, i >> 8, Color(rows[i], 1, 0))
	return ImageTexture.create_from_image(image)


static func _sample(channel: int, code: String) -> String:
	if channel >= 0 and channel < 4:
		return code + [".r", ".g", ".b", ".a"][channel]
	return "dot(" + code + ".rgb, vec3(0.33333333))"


## Remember who owns the source before installing a generated surface override.
static func for_surface(side: Dictionary, node: MeshInstance3D, surface: int, anchor := 0.0, height := 0.0) -> ShaderMaterial:
	var source := node.get_active_material(surface) as StandardMaterial3D
	var slots: Array = node.mesh.get_meta("greenware_slots", [])
	if surface >= slots.size() or node.material_override != null:
		push_error("Use an imported surface without a whole-mesh override, or wire the include directly.")
		return null
	return make_material(side, source, anchor, height, source != slots[surface].bound)


## Each slot gets its own material. Supply the level-zero height if wind
## has no reference height. Update the control uniform to set time and slide.
static func make_material(side: Dictionary, source: StandardMaterial3D, anchor := 0.0, height := 0.0, manual = null) -> ShaderMaterial:
	if source == null or source.transparency != BaseMaterial3D.TRANSPARENCY_DISABLED \
			or source.normal_enabled or (source.emission_enabled and source.emission_texture != null) or source.ao_enabled \
			or side.has("skeleton") or side.has("joints"):
		push_error("For alpha, custom effects or posed meshes, include behaviours.gdshaderinc in the project shader.")
		return null
	var fallback_height := height
	var wind := false
	var vertex_paint := source.vertex_color_use_as_albedo
	var low := Vector4(1, 1, 1, 0)
	var high := Vector4(1, 1, 1, 1)
	for b in side.get("behaviours", []):
		if b.name == "wind":
			wind = true
			height = b.get("reference_height", height)
		if b.name == "colour_ramp":
			if b.get("vertex_colour") == "paint_times_tint":
				vertex_paint = true
				continue
			if b.get("vertex_colour") == "tint":
				vertex_paint = false
			low = Vector4(b.root[0], b.root[1], b.root[2], b.root_height)
			high = Vector4(b.tip[0], b.tip[1], b.tip[2], b.reference_height)
	if not wind:
		height = 1.0
	if height <= 0.0 or not is_finite(height):
		push_error("Supply the full level-zero height in metres.")
		return null
	var families: ImageTexture
	if wind and side.has("wind_anchors"):
		families = _families(side)
		if families == null:
			push_error("Invalid wind anchors. Rebuild the asset.")
			return null
	var shader := Shader.new()
	shader.code = """shader_type spatial;
render_mode %s;
#include "%s"
uniform vec4 control;
uniform vec4 bottom_tint;
uniform vec4 top_tint;
uniform vec4 base : source_color;
uniform vec3 emission;
uniform sampler2D base_map : source_color, hint_default_white, filter_linear_mipmap;
uniform sampler2D metal_map : hint_default_white, filter_linear_mipmap;
uniform sampler2D rough_map : hint_default_white, filter_linear_mipmap;
uniform sampler2D families : filter_nearest, repeat_disable;
uniform float metal;
uniform float rough;
varying vec3 multiplier;
void vertex() {
    vec4 p = vec4(VERTEX.x, -VERTEX.z, VERTEX.y, %s);
    vec4 d = vec4(%s, %s, %s, clamp(%s, 0.0, 1.0));
    vec4 local_control = control;
    %s
    vec3 offset = gw_offset(p, d, local_control);
    VERTEX += gw_to_godot(offset);
    multiplier = gw_colour_ramp(p.z + offset.z, bottom_tint, top_tint) * %s;
}
void fragment() {
    ALBEDO = base.rgb * texture(base_map, UV).rgb * multiplier;
    EMISSION = emission;
    METALLIC = metal * %s;
    ROUGHNESS = rough * %s;
}""" % [["cull_back", "cull_front", "cull_disabled"][source.cull_mode],
			LIBRARY, _field(side, "phase"), _field(side,"slide.x"), _field(side,"slide.y"), _field(side,"slide.z"),
			_field(side, "kind") if wind else "0.0",
			("int part_id = int(round(%s)); vec2 family = texelFetch(families, ivec2(part_id %% 256, part_id / 256), 0).rg; local_control.x = family.x; d.w = family.y;" % _field(side, "part")) if families else "",
			"COLOR.rgb" if vertex_paint else "vec3(1.0)",
			_sample(source.metallic_texture_channel, "texture(metal_map, UV)") if source.metallic_texture else "1.0",
			_sample(source.roughness_texture_channel, "texture(rough_map, UV)") if source.roughness_texture else "1.0"]
	var result := ShaderMaterial.new()
	result.shader = shader
	result.set_shader_parameter("control", Vector4(anchor, height, 0, 0))
	result.set_shader_parameter("bottom_tint", low)
	result.set_shader_parameter("top_tint", high)
	result.set_shader_parameter("base", source.albedo_color)
	if source.albedo_texture:
		result.set_shader_parameter("base_map", source.albedo_texture)
	if source.metallic_texture:
		result.set_shader_parameter("metal_map", source.metallic_texture)
	if source.roughness_texture:
		result.set_shader_parameter("rough_map", source.roughness_texture)
	if families:
		result.set_shader_parameter("families", families)
	result.set_shader_parameter("metal", source.metallic)
	result.set_shader_parameter("rough", source.roughness)
	var glow := source.emission.srgb_to_linear()
	var brightness := source.emission_energy_multiplier if source.emission_enabled else 0.0
	result.set_shader_parameter("emission", Vector3(glow.r, glow.g, glow.b) * brightness)
	var defaults := {}
	for uniform_name in ["bottom_tint", "top_tint", "base", "emission", "metal", "rough", "base_map", "metal_map", "rough_map"]:
		defaults[uniform_name] = result.get_shader_parameter(uniform_name)
	result.set_meta("greenware_behaviour", {"hash": shader.code.sha256_text(), "anchor": anchor, "manual": manual,
			"source": source if manual != false else null,
			"height": fallback_height, "control": Vector4(anchor, height, 0, 0), "defaults": defaults})
	return result


## Keep a placement's phase and project edits. Build the data table, channels
## and authored defaults from the candidate. Never change the working material.
static func refresh(side: Dictionary, source: Material, previous: ShaderMaterial, bound: Material = null) -> ShaderMaterial:
	var saved: Dictionary = previous.get_meta("greenware_behaviour")
	var manual = saved.get("manual")
	if manual == null:
		manual = saved.get("source") != null and saved.source != bound
	if manual:
		source = saved.get("source")
	if previous.shader == null or previous.shader.code.sha256_text() != saved.hash or not (source is StandardMaterial3D):
		push_error("Keep the edited shader. Import this revision separately and reconnect its behaviour inputs.")
		return null
	var next := make_material(side, source, saved.anchor, saved.height, manual)
	if next == null:
		return null
	for key in saved.defaults:
		var old = previous.get_shader_parameter(key)
		if old != saved.defaults[key]:
			next.set_shader_parameter(key, old)
	var old_control: Vector4 = previous.get_shader_parameter("control")
	var control: Vector4 = next.get_shader_parameter("control")
	if not is_equal_approx(old_control.x, saved.control.x):
		control.x = old_control.x
	if not is_equal_approx(old_control.y, saved.control.y):
		control.y = old_control.y
	control.z = old_control.z
	control.w = old_control.w
	next.set_shader_parameter("control", control)
	next.resource_name = previous.resource_name
	return next
