// Z-up rest coordinates in metres. Pack phase in point_phase.w and the
// inherited motion mask in travel_mask.w. control = anchor, height, turns, blend.
vec3 gw_level_slide(vec3 delta, float fraction) {
    return delta * clamp(fraction, 0.0, 1.0);
}
vec3 gw_wind(float z, float phase, float moving, vec4 control) {
    float rise = z - control.x;
    float beat = sin(6.28318530718 * (control.z + phase));
    return vec3(0.085, -0.025, 0.0) * (beat * moving * rise * rise / control.y);
}
vec3 gw_offset(vec4 point_phase, vec4 travel_mask, vec4 control) {
    vec3 travel = gw_level_slide(travel_mask.xyz, control.w);
    return travel + gw_wind(point_phase.z + travel.z, point_phase.w - 0.25 * travel.x, travel_mask.w, control);
}
vec3 gw_colour_ramp(float z, vec4 root, vec4 tip) {
    return mix(root.rgb, tip.rgb, clamp((z - root.w) / tip.w, 0.0, 1.0));
}
vec3 gw_to_godot(vec3 direction) {
    return vec3(direction.x, direction.z, -direction.y);
}
