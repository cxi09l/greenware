// Which part each pixel shows (M2-08): every triangle drawn solid and unlit, in its vertices' colour, which holds
// the part's number plus one, as red and green bytes.
struct Frame {
    camera: mat4x4f,
};
@group(0) @binding(0) var<uniform> frame: Frame;

struct Vertex {
    @location(0) p: vec3f,
    @location(3) colour: vec4f,
};
struct Surface {
    @builtin(position) clip: vec4f,
    @location(0) colour: vec4f,
};
@vertex fn ids_vertex(v: Vertex) -> Surface {
    var s: Surface;
    s.clip = frame.camera * vec4f(v.p, 1.0);
    s.colour = v.colour;
    return s;
}
@fragment fn ids_fragment(s: Surface) -> @location(0) vec4f {
    return s.colour;
}
