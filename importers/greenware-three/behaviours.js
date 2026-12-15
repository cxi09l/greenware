// Optional entry point for WebGPURenderer (including its WebGL2 backend).
// Keep the ordinary GLTFLoader path free of node-material dependencies.
import { Float32BufferAttribute, MeshStandardNodeMaterial, Vector4 } from "three/webgpu";
import { attribute, bufferAttribute, clamp, float, materialColor, mix, positionLocal, sin, uniform, varying,
         vec3, vec4 } from "three/tsl";

// p = Z-up rest point + phase, d = displacement in that frame + wind mask,
// c = family anchor Z, reference height, turns and slide fraction.
// The last component of each RGB multiplier is ramp origin and length, respectively.
export function greenwareNodes(p, d, c, root, tip) {
  const shift = d.xyz.mul(clamp(c.w, 0, 1));
  const z = p.z.add(shift.z);
  const h = z.sub(c.x);
  const beat = sin(c.z.add(p.w).sub(shift.x.mul(.25)).mul(2 * Math.PI));
  const wind = vec3(.085, -.025, 0).mul(beat.mul(d.w).mul(h).mul(h).div(c.y));
  const tint = mix(root.xyz, tip.xyz, clamp(z.sub(root.w).div(tip.w), 0, 1));
  return { offset: shift.add(wind), tint };
}

function loadedValue(side, mesh, name, fallback = 0) {
  const key = side.values[name];
  if (!key) return float(fallback);
  const attr = "uv" + key.set;
  if (!mesh.geometry.getAttribute(attr)) throw new Error("Missing " + attr + " for " + name);
  return attribute(attr, "vec2")[key.channel];
}

function family(side, mesh) {
  const part = side.values.part;
  const ids = mesh.geometry.getAttribute("uv" + part.set);
  const table = side.wind_anchors;
  if (!ids || table.length !== side.parts.length) throw new Error("Missing wind anchors. Rebuild the asset.");
  const data = new Float32Array(2 * ids.count);
  for (let i = 0; i < ids.count; i++) {
    const id = part.channel === "x" ? ids.getX(i) : ids.getY(i);
    const z = table[id];
    if (z === null) continue;
    if (!Number.isFinite(z)) throw new Error("Invalid wind anchor on part " + id + ". Rebuild the asset.");
    data[2*i] = z;
    data[2*i+1] = 1;
  }
  return bufferAttribute(new Float32BufferAttribute(data, 2));
}

// Make a new material for a batch whose local frame is the asset's glTF frame.
// For articulated parts use greenwareNodes with rest points and vectors in one
// common frame. The project retains its own material, clock and level selector.
export function behaviourMaterial(side, mesh, { anchor, height, turns = uniform(0),
                                              slide = uniform(0), moving } = {}, source = mesh.material,
                                  manual = source?.uuid !== mesh.userData.greenwareSlot?.bound) {
  if (mesh.isSkinnedMesh || side.skeleton || side.joints?.length) {
    throw new TypeError("Use greenwareNodes with the rest coordinates and the articulated mesh's own transform.");
  }
  if (!source?.isMeshStandardMaterial || source.isMeshPhysicalMaterial || source.isNodeMaterial) {
    throw new TypeError("Pass a plain standard material, or wire greenwareNodes into your project material.");
  }
  const wind = side.behaviours?.find(b => b.name === "wind");
  const ramp = side.behaviours?.find(b => b.name === "colour_ramp");
  const ref = wind ? (wind.reference_height ?? height) : 1;
  if (!(ref > 0 && Number.isFinite(ref))) throw new RangeError("Supply the level-zero height in metres.");
  const field = (name) => loadedValue(side, mesh, name);
  const rooted = wind && side.wind_anchors ? family(side, mesh) : null;
  const on = wind ? (moving ?? rooted?.y ?? clamp(field("kind"), 0, 1)) : float(0);
  const p = vec4(positionLocal.x, positionLocal.z.negate(), positionLocal.y, field("phase"));
  const d = vec4(field("slide.x"), field("slide.y"), field("slide.z"), on);
  const c = vec4(anchor ?? rooted?.x ?? 0, ref, turns, slide);
  const root = ramp ? new Vector4(...ramp.root, ramp.root_height) : new Vector4(1, 1, 1, 0);
  const tip = ramp ? new Vector4(...ramp.tip, ramp.reference_height) : new Vector4(1, 1, 1, 1);
  const { offset, tint } = greenwareNodes(p, d, c, uniform(root), uniform(tip));
  const material = new MeshStandardNodeMaterial();
  // Copy the glTF PBR settings without sharing mutable colour objects.
  for (const key of Object.keys(source)) {
    if (!(key in material) || ["id", "uuid", "version", "type", "userData", "_listeners"].includes(key)
        || key.startsWith("_") || key.startsWith("is")) continue;
    const value = source[key];
    if (typeof value === "function") continue;
    if (value === null || typeof value !== "object" || value.isTexture) material[key] = value;
    else if (value.isColor || value.isVector2) material[key] = value.clone();
  }
  material.positionNode = positionLocal.add(vec3(offset.x, offset.z, offset.y.negate()));
  if (ramp?.vertex_colour === "tint") material.vertexColors = false;
  if (ramp?.vertex_colour === "paint_times_tint") material.vertexColors = true;
  else if (ramp) material.colorNode = materialColor.mul(vec4(varying(tint), 1));
  // The attribute buffer, channels and ramp belong to this geometry. The clock
  // and edits to ordinary material properties belong to the placement.
  const options = { anchor, height, turns, slide, moving };
  const generatedPosition = material.positionNode, generatedColour = material.colorNode;
  const values = {};
  for (const key of Object.keys(material)) {
    const v = material[key];
    if (key.startsWith("_") || key.startsWith("is") || ["uuid","version","type"].includes(key)) continue;
    if (v?.isColor || v?.isVector2) values[key] = v.clone();
    else if (v === null || ["boolean","number","string"].includes(typeof v) || v?.isTexture) values[key] = v;
  }
  material[Symbol.for("greenware.rebindBehaviour")] = (next, object, base, roleChange = false) => {
    if (roleChange && manual) return material;
    if (material.positionNode !== generatedPosition || material.colorNode !== generatedColour) {
      throw new Error("Keep the edited shader. Load the revised asset separately and wire its new values into the shader.");
    }
    const revised = behaviourMaterial(next, object, options, manual ? source : base, manual).material;
    for (const [key, before] of Object.entries(values)) {
      const current = material[key];
      if (before?.isColor || before?.isVector2) {
        if (!before.equals(current)) revised[key] = current.clone();
      } else if (before !== current) revised[key] = current;
    }
    return revised;
  };
  return { material, turns, slide };
}
