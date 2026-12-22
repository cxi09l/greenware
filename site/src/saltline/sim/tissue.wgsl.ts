// The soft tissue and muscle kernels, the only implementation of them:
// anchor -> substeps x integrate (ping-pong) -> finish. Control points are
// lightly damped springs driven by the acceleration of their skinned anchor and
// coupled to their neighbours, so motion travels over the surface. Effort
// stiffens them, quiets them and swells the surface along its normal. Only
// surface displacement comes out of this; nothing is modelled inside the body.

import { ADJACENT_MASK, BONE_COUNT } from './skeleton.ts';
import { TISSUE_ANCHOR, TISSUE_CTRL, TISSUE_FRAME, TISSUE_STATE, WORKGROUP, wgslStruct } from './layout.ts';

export const TISSUE_WGSL = /* wgsl */ `
${wgslStruct(TISSUE_CTRL)}
${wgslStruct(TISSUE_ANCHOR)}
${wgslStruct(TISSUE_STATE)}
${wgslStruct(TISSUE_FRAME)}

@group(0) @binding(0) var<uniform> frame: TissueFrame;
@group(0) @binding(1) var<storage, read> ctrl: array<TissueCtrl>;
@group(0) @binding(2) var<storage, read> cedges: array<u32>;
@group(0) @binding(3) var<storage, read_write> anchors: array<TissueAnchor>;
@group(0) @binding(4) var<storage, read> source: array<TissueState>;
@group(0) @binding(5) var<storage, read_write> dest: array<TissueState>;
@group(0) @binding(6) var<storage, read> bones: array<mat4x4f>;
@group(0) @binding(7) var<storage, read_write> disp: array<vec4f>;

const BONES_PER: u32 = ${BONE_COUNT}u;
const ADJACENT: array<u32, ${BONE_COUNT}> = array<u32, ${BONE_COUNT}>(${Array.from(ADJACENT_MASK, (m) => `${m}u`).join(', ')});

@compute @workgroup_size(${WORKGROUP})
fn anchor(@builtin(global_invocation_id) gid: vec3u) {
  let i = gid.x;
  if (i >= frame.dims.x) { return; }
  let c = ctrl[i];
  let m0 = bones[c.b.x];
  let m1 = bones[c.b.y];
  let w = c.k.x;
  let point = vec4f(c.p.xyz, 1.0);
  let p = (m0 * point).xyz * w + (m1 * point).xyz * (1.0 - w);
  let dir = vec4f(c.n.xyz, 0.0);
  var n = (m0 * dir).xyz * w + (m1 * dir).xyz * (1.0 - w);
  n = n / max(1e-8, length(n));
  var a = anchors[i];
  var valid = a.p.w;
  if (frame.dims.w == 1u || valid < 0.5 || distance(p, a.p.xyz) > 0.5) { valid = 0.0; }
  if (valid < 0.5) {
    a.q = vec4f(p, 0.0);
    a.r = vec4f(p, 0.0);
  } else {
    a.r = a.q;
    a.q = a.p;
  }
  valid = min(3.0, valid + 1.0);
  a.p = vec4f(p, valid);
  var acc = vec3f(0.0);
  if (valid > 2.5) {
    let dt = frame.step.y;
    let dp = frame.step.z;
    acc = ((p - a.q.xyz) / dt - (a.q.xyz - a.r.xyz) / dp) * (2.0 / (dt + dp));
    // Walking accelerations pass nearly whole; footfalls and landings are folded
    // in smoothly so they do not pin the surface at its travel limit.
    acc *= frame.step.w / sqrt(frame.step.w * frame.step.w + dot(acc, acc));
  }
  a.acc = vec4f(acc, 0.0);
  a.nrm = vec4f(n, 0.0);
  anchors[i] = a;
}

fn step_one(i: u32, hit: bool) {
  let c = ctrl[i];
  let a = anchors[i];
  let gain = c.p.w;
  if (gain == 0.0 || a.p.w < 1.5) {
    dest[i] = TissueState(vec4f(0.0), vec4f(0.0));
    return;
  }
  let slot_i = u32(c.k.w);
  let act = frame.slots[slot_i].x;
  let gs = frame.slots[slot_i].y;
  let stiff = frame.slots[slot_i].w;
  let tense = min(1.0, act);               // the region's effort
  let omega = c.k.y * (1.0 + stiff * tense);
  let zeta = c.k.z * bitcast<f32>(frame.misc.y);
  let travel = max(c.n.w * bitcast<f32>(frame.misc.z), 1e-6);
  let h = frame.step.x;
  var u = source[i].u.xyz;
  var v = source[i].v.xyz;
  // A tensed muscle takes less of the body's motion.
  var f = -a.acc.xyz * (gain * gs * (1.0 - 0.45 * tense));
  let first = c.b.z;
  let count = c.b.w;
  if (count > 0u) {
    var l = vec3f(0.0);
    var lv = vec3f(0.0);
    for (var k = 0u; k < count; k++) {
      let other = source[cedges[first + k]];
      l += other.u.xyz - u;
      lv += other.v.xyz - v;
    }
    // Neighbours pull, which carries a wave along; a little damping between them keeps it smooth.
    f += (l * (c.e.y * omega * omega) + lv * (0.15 * omega)) / f32(count);
  }
  if (hit) {
    let b0 = c.b.x;
    for (var k = 0u; k < frame.misc.x; k++) {
      let ha = frame.hits[2u * k];
      let hb = frame.hits[2u * k + 1u];
      let bone = u32(hb.w);
      if (bone / BONES_PER != b0 / BONES_PER) { continue; }
      if (((ADJACENT[b0 % BONES_PER] >> (bone % BONES_PER)) & 1u) == 0u) { continue; }
      let d = a.p.xyz + u - ha.xyz;
      v += hb.xyz * (exp(-dot(d, d) / (ha.w * ha.w)) * gs / c.e.x);
    }
  }
  // The spring stiffens as the patch nears its travel, so there is no dead stop.
  let near = dot(u, u) / (travel * travel);
  let k2 = omega * omega * (1.0 + near * near);
  v = (v + h * (f - k2 * u)) / (1.0 + 2.0 * zeta * omega * h + k2 * h * h);
  u += h * v;
  // Rest: stop the last invisible ringing.
  if (length(u) < 1.5e-4 && length(v) < 2e-3 && length(f) < 0.05) {
    u = vec3f(0.0);
    v = vec3f(0.0);
  }
  dest[i] = TissueState(vec4f(u, 0.0), vec4f(v, 0.0));
}

@compute @workgroup_size(${WORKGROUP})
fn integrate(@builtin(global_invocation_id) gid: vec3u) {
  if (gid.x < frame.dims.x) { step_one(gid.x, false); }
}

@compute @workgroup_size(${WORKGROUP})
fn integrate_hit(@builtin(global_invocation_id) gid: vec3u) {
  if (gid.x < frame.dims.x) { step_one(gid.x, true); }
}

@compute @workgroup_size(${WORKGROUP})
fn finish(@builtin(global_invocation_id) gid: vec3u) {
  let i = gid.x;
  if (i >= frame.dims.x) { return; }
  let c = ctrl[i];
  let slot_i = u32(c.k.w);
  let act = frame.slots[slot_i].x;
  let flex = frame.slots[slot_i].z * act * c.e.z;
  var u = source[i].u.xyz;
  // Whatever still overshoots the travel folds smoothly back under it.
  let travel = c.n.w * bitcast<f32>(frame.misc.z);
  let len = length(u);
  if (len > 1e-6 && travel > 0.0) {
    let r = len / (1.25 * travel);
    u *= inverseSqrt(sqrt(1.0 + r * r * r * r));
  }
  disp[i] = vec4f(u + anchors[i].nrm.xyz * flex, act);
}
`;
