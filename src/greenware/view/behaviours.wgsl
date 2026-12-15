// Greenware behaviour reference. Inputs and results in the asset's rest frame
// (metres, Z up, front -Y). Convert displacements as directions, never as points.
fn gw_gust(radians: f32, phase: f32) -> vec2f {
    return vec2f(0.085, 0.025) * sin(radians + 6.2831853 * phase);
}
fn gw_level_slide(delta: vec3f, amount: f32) -> vec3f {
    return delta * clamp(amount, 0., 1.);
}
fn gw_colour_ramp(z: f32, root: vec4f, tip: vec4f) -> vec3f {
    // root.w is a height above the asset origin. tip.w is the ramp's length.
    return mix(root.rgb, tip.rgb, clamp((z - root.w) / tip.w, 0., 1.));
}
fn gw_wind(z: f32, phase: f32, moving: f32, control: vec4f) -> vec3f {
    // control = family anchor height, reference height, turns, slide fraction
    let h = (z - control.x) / control.y;
    let d = gw_gust(control.z * 6.2831853, phase);
    return vec3f(d.x, -d.y, 0.) * h * h * control.y * moving;
}
fn gw_offset(position_phase: vec4f, slide_active: vec4f, control: vec4f) -> vec3f {
    let travel = gw_level_slide(slide_active.xyz, control.w);
    // A beat belongs to a place. Coincident edges must stay together in a gust.
    let phase = position_phase.w - 0.25 * travel.x;
    return travel + gw_wind(position_phase.z + travel.z, phase, slide_active.w, control);
}
