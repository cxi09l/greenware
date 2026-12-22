// The cloth solver. This is the only implementation of it: cloth.ts packs the
// records and orders the dispatches, and test/sim/gpu_check.py measures what
// these kernels do on the real garments.
//
// The "target" of a vertex is where skinning plus soft tissue puts it this
// frame. Every garment stays near its target: the simulation adds lag, sway and
// contact to the skinned fit, within a distance per vertex.

import {
  CAPSULE, CLOTH_FRAME, CLOTH_TARGET, CLOTH_VERT, SLOT, WORKGROUP, wgslStruct,
} from './layout.ts';

export const CLOTH_WGSL = /* wgsl */ `
${wgslStruct(CLOTH_VERT)}
${wgslStruct(CLOTH_TARGET)}
${wgslStruct(CAPSULE)}
${wgslStruct(CLOTH_FRAME)}
${wgslStruct(SLOT)}

@group(0) @binding(0) var<uniform> frame: ClothFrame;
@group(0) @binding(1) var<uniform> slot: Slot;
@group(0) @binding(2) var<storage, read> vert: array<ClothVert>;
@group(0) @binding(3) var<storage, read_write> goals: array<ClothTarget>;
@group(0) @binding(4) var<storage, read_write> pos: array<vec4f>;      // w = inverse mass, 0 = pinned
@group(0) @binding(5) var<storage, read_write> prev: array<vec4f>;     // position at the start of the substep
@group(0) @binding(8) var<storage, read> bones: array<mat4x4f>;
@group(0) @binding(9) var<storage, read> caps: array<Capsule>;
@group(0) @binding(6) var<storage, read> live: array<u32>;             // the vertices the solver passes visit
@group(0) @binding(7) var<storage, read_write> refs: array<f32>;       // per neighbour entry: its length this frame
@group(0) @binding(10) var<storage, read> disp: array<vec4f>;          // soft tissue and muscle displacement
@group(0) @binding(13) var<storage, read> nadj: array<u32>;
@group(0) @binding(14) var<storage, read_write> outv: array<vec4f>;    // 4 per vertex, read by the vertex shader
@group(0) @binding(15) var<storage, read> nbr: array<u32>;
@group(0) @binding(16) var<storage, read_write> next: array<vec4f>;    // ping-pong pass output

// Pose every vertex: skinned position, plus soft tissue displacement = target.
@compute @workgroup_size(${WORKGROUP})
fn skin(@builtin(global_invocation_id) gid: vec3u) {
  let i = gid.x;
  if (i >= frame.dims.x) { return; }
  let v = vert[i];
  let m = bones[v.j.x] * v.w.x + bones[v.j.y] * v.w.y + bones[v.j.z] * v.w.z + bones[v.j.w] * v.w.w;
  var p = (m * vec4f(v.p.xyz, 1.0)).xyz;
  var n = (m * vec4f(v.n.xyz, 0.0)).xyz;
  n = n / max(1e-8, length(n));
  goals[i].s = vec4f(p, 0.0);
  for (var k = 0u; k < 4u; k++) {
    if (v.cw[k] != 0.0) { p += disp[v.c[k]].xyz * v.cw[k]; }
  }
  let last = goals[i].p1.xyz;
  if (frame.dims.w == 1u || distance(p, last) > frame.coll.y) {
    goals[i].p0 = vec4f(p, 1.0);
    pos[i] = vec4f(p, pos[i].w);
    prev[i] = vec4f(p, 0.0);
  } else {
    goals[i].p0 = vec4f(last, 1.0);
  }
  goals[i].p1 = vec4f(p, 1.0);
  goals[i].n1 = vec4f(n, 0.0);
  // At zero fabric every vertex is pinned, so the cloth is exactly its target.
  // A pinned vertex goes straight there: most are visited by nothing else.
  let w = select(0.0, v.k.x, frame.amt.x > 0.0);
  if (w == 0.0) { pos[i] = vec4f(p, 0.0); } else { pos[i].w = w; }
}

// The length every neighbour pair has this frame in the skinned fit.
@compute @workgroup_size(${WORKGROUP})
fn lengths(@builtin(global_invocation_id) gid: vec3u) {
  if (gid.x >= slot.s.z) { return; }
  let i = live[gid.x];
  let start = nbr[2u * i];
  let count = nbr[2u * i + 1u];
  let t = goals[i].p1.xyz;
  for (var k = 0u; k < count; k++) {
    let e = start + 2u * k;
    refs[e / 2u] = distance(t, goals[nbr[e]].p1.xyz);
  }
}

// Integrate one substep: gravity, air, and the pull back to the fit.
@compute @workgroup_size(${WORKGROUP})
fn predict(@builtin(global_invocation_id) gid: vec3u) {
  if (gid.x >= slot.s.z) { return; }
  let i = live[gid.x];
  let s = slot.s.x;
  let h = frame.step.x;
  let t0 = mix(goals[i].p0.xyz, goals[i].p1.xyz, frame.alpha[s].x);
  let t1 = mix(goals[i].p0.xyz, goals[i].p1.xyz, frame.alpha[s].y);
  if (pos[i].w == 0.0) {
    pos[i] = vec4f(t1, 0.0);
    prev[i] = vec4f(t1, 0.0);
    return;
  }
  let inertia = frame.step.z;
  var vt = (t1 - t0) / h * inertia;     // velocity the vertex is damped toward
  let n = goals[i].n1.xyz;
  // Velocity is what the vertex really moved last substep, corrections included.
  let moved_h = select(h, frame.step.y, s == 0u);
  var v = (pos[i].xyz - prev[i].xyz) / moved_h + frame.gravity.xyz * (h * vert[i].s.y);
  v += n * (frame.wind.w * h * dot(frame.wind.xyz - v, n));
  let x = pos[i].xyz + (t1 - t0) * (1.0 - inertia);
  // Implicit damped spring toward the moving target; more fabric makes it softer.
  let om = 6.283185307 * vert[i].s.x / clamp(frame.amt.x, 0.5, 2.5);
  let c = 2.0 * frame.limit.y * frame.amt.y * om;
  let k2 = om * om;
  v = (v + h * (k2 * (t1 - x) + c * vt)) / (1.0 + c * h + k2 * h * h);
  let speed = length(v - vt);
  if (speed > frame.coll.x) { v = vt + (v - vt) * (frame.coll.x / speed); }
  prev[i] = vec4f(x, 0.0);
  pos[i] = vec4f(x + v * h, pos[i].w);
}

// Keep each vertex in its allowed region: body capsules, max distance, backstop.
@compute @workgroup_size(${WORKGROUP})
fn project(@builtin(global_invocation_id) gid: vec3u) {
  if (gid.x >= slot.s.z) { return; }
  let i = live[gid.x];
  let w = pos[i].w;
  if (w == 0.0) { return; }
  let v = vert[i];
  let s = slot.s.x;
  let a0 = frame.alpha[s].x;
  let a1 = frame.alpha[s].y;
  let amount = frame.amt.x;
  var x = pos[i].xyz;
  let t = mix(goals[i].p0.xyz, goals[i].p1.xyz, a1);
  let thick = v.k.y;
  let p0 = prev[i].xyz;
  var first = 0u;
  var last = frame.dims.y;
  let per = u32(frame.coll.z);
  if (per > 0u) {
    first = v.o.x * per;
    last = min(last, first + per);
  }
  let cur = u32(frame.coll.w);
  for (var c = first; c < last; c++) {
    let before = caps[c];
    let now = caps[cur + c];
    let ea = mix(before.a, now.a, a1);
    let eb = mix(before.b, now.b, a1);
    let u = eb.xyz - ea.xyz;
    let l2 = max(dot(u, u), 1e-12);
    let tt = clamp(dot(x - ea.xyz, u) / l2, 0.0, 1.0);
    let cx = ea.xyz + u * tt;
    let ft = clamp(dot(t - ea.xyz, u) / l2, 0.0, 1.0);
    let target_off = t - (ea.xyz + u * ft);
    // Never push cloth further out than its own fit stands.
    let rad = min(mix(ea.w, eb.w, tt) + thick, length(target_off));
    let d = x - cx;
    let dl = length(d);
    if (dl >= rad) { continue; }
    var n = vec3f(0.0, 1.0, 0.0);
    if (dl > 1e-7) { n = d / dl; }
    var out_to = cx + n * rad;
    // Cloth leaves on the side its target is on: a limb cannot carry it through,
    // and neighbours cannot be parted to opposite sides.
    var side = target_off - u * (dot(target_off, u) / l2);
    if (length(side) > 1e-6) {
      side = normalize(side);
      if (dot(n, side) < -0.3) { out_to = cx + normalize(n + side * 1.5) * rad; }
    }
    let depth = distance(out_to, x);
    x = out_to;
    // Friction against the capsule's own motion at the contact.
    let was = mix(mix(before.a.xyz, now.a.xyz, a0), mix(before.b.xyz, now.b.xyz, a0), tt);
    var slide = (x - p0) + (was - cx);
    slide -= n * dot(slide, n);
    let rl = length(slide);
    if (rl > 1e-9) { x -= slide * min(1.0, v.k.z * depth / rl); }
  }
  // Max distance and backstop come last: a limb crossing the body must not
  // push cloth out of its allowed region.
  let off = x - t;
  let far = length(off);
  let md = v.p.w * amount;
  if (far > md) { x = t + off * (md / far); }
  if (v.n.w >= 0.0) {
    let n = goals[i].n1.xyz;
    let sink = v.n.w * min(1.0, amount);
    let sd = dot(x - t, n);
    if (sd < -sink) { x += n * (-sink - sd); }
  }
  pos[i] = vec4f(x, w);
}

// Stretch, bend and strain limit in one Jacobi pass: read pos, write next. Each
// vertex takes its mass share of every neighbour's error.
//  - Every edge is pulled toward its length this frame, averaged over the edges
//    and over-relaxed; bend pairs likewise, much softer.
//  - An edge may be maxStrain longer than the longer of its bind and current
//    length; the excess is averaged over the edges that break that bound, so a
//    single long edge is corrected in full.
// A pinned neighbour gives nothing back. This relaxes toward the bound; it does
// not guarantee it (gpu_check.py reports what is left).
@compute @workgroup_size(${WORKGROUP})
fn relax(@builtin(global_invocation_id) gid: vec3u) {
  if (gid.x >= slot.s.z) { return; }
  let i = live[gid.x];
  let p = pos[i];
  // Still the iterate before pos, for the passes that accelerate.
  let before = next[i].xyz;
  next[i] = p;
  if (p.w == 0.0) { return; }
  let start = nbr[2u * i];
  let count = nbr[2u * i + 1u];
  let slack = 1.0 + frame.limit.x;
  var pull = vec3f(0.0);
  var bend = vec3f(0.0);
  var over = vec3f(0.0);
  var pulls = 0.0;
  var bends = 0.0;
  var overs = 0.0;
  for (var k = 0u; k < count; k++) {
    let e = start + 2u * k;
    let q = pos[nbr[e]];
    let bind = bitcast<f32>(nbr[e + 1u]);
    let rest = refs[e / 2u];
    let d = p.xyz - q.xyz;
    let len = max(length(d), 1e-9);
    let share = d * (p.w / (p.w + q.w) / len);
    if (bind < 0.0) {
      bend -= share * (len - rest);
      bends += 1.0;
    } else {
      pull -= share * (len - rest);
      pulls += 1.0;
      let longest = max(rest, bind) * slack;
      if (len > longest) {
        over -= share * (len - longest);
        overs += 1.0;
      }
    }
  }
  var step = pull * (frame.limit.z * frame.limit.w / max(pulls, 1.0))
    + bend * (vert[i].s.z / max(bends, 1.0)) + over / max(overs, 1.0);
  let weight = bitcast<f32>(slot.s.w);
  if (weight != 1.0) { step = mix(before, p.xyz + step, weight) - p.xyz; }
  next[i] = vec4f(p.xyz + step, p.w);
  // What the passes after the last substep correct is spread over the frame,
  // not over that one substep: taken as velocity in full it sets resting cloth
  // ringing from frame to frame.
  if (slot.s.x >= 2u) { prev[i] = vec4f(prev[i].xyz + step * (1.0 - 1.0 / f32(frame.dims.z)), 0.0); }
}

// Evens out the offsets from the target on fitted cloth, so hems and armholes
// do not turn ragged between neighbouring samples. A swing the neighbourhood
// shares passes through unchanged. Reads pos, writes next.
@compute @workgroup_size(${WORKGROUP})
fn smooth_offsets(@builtin(global_invocation_id) gid: vec3u) {
  if (gid.x >= slot.s.z) { return; }
  let i = live[gid.x];
  let p = pos[i];
  next[i] = p;
  let count = nbr[2u * i + 1u];
  if (p.w == 0.0 || vert[i].s.z == 0.0 || count == 0u) { return; }
  let start = nbr[2u * i];
  var around = vec3f(0.0);
  var edges = 0.0;
  for (var k = 0u; k < count; k++) {
    let e = start + 2u * k;
    if (bitcast<f32>(nbr[e + 1u]) < 0.0) { continue; }
    let j = nbr[e];
    around += pos[j].xyz - goals[j].p1.xyz;
    edges += 1.0;
  }
  if (edges == 0.0) { return; }
  let t = goals[i].p1.xyz;
  let evened = t + mix(p.xyz - t, around / edges, 0.5);
  next[i] = vec4f(evened, p.w);
  prev[i] = vec4f(prev[i].xyz + (evened - p.xyz), 0.0);   // evening out adds no speed
}

// Normals of the simulated and the purely skinned cage, and the record the vertex stage reads.
@compute @workgroup_size(${WORKGROUP})
fn normals(@builtin(global_invocation_id) gid: vec3u) {
  let i = gid.x;
  if (i >= frame.dims.x) { return; }
  let start = nadj[2u * i];
  let count = nadj[2u * i + 1u];
  let a = pos[i].xyz;
  let sa = goals[i].s.xyz;
  var moved = vec3f(0.0);
  var skinned = vec3f(0.0);
  for (var k = 0u; k < count; k++) {
    let ib = nadj[start + 2u * k];
    let ic = nadj[start + 2u * k + 1u];
    moved += cross(pos[ib].xyz - a, pos[ic].xyz - a);
    skinned += cross(goals[ib].s.xyz - sa, goals[ic].s.xyz - sa);
  }
  // Without a usable surface both normals fall back to the same one: no rotation.
  if (length(moved) > 1e-12 && length(skinned) > 1e-12) {
    moved = normalize(moved);
    skinned = normalize(skinned);
  } else {
    moved = goals[i].n1.xyz;
    skinned = moved;
  }
  outv[4u * i] = vec4f(sa, 0.0);          // skinned position
  outv[4u * i + 1u] = vec4f(a - sa, 0.0); // what the simulation adds to it
  outv[4u * i + 2u] = vec4f(skinned, 0.0);
  outv[4u * i + 3u] = vec4f(moved, 0.0);
}
`;
