// Cloth, soft tissue and muscle for the player. Cages are built at load from
// whatever characters are loaded; simulation runs on the GPU and the render
// vertex stage reads it straight from storage buffers. Per frame the CPU sends
// only bone matrices, capsules and control values. Without a WebGPU backend
// createSecondary returns null and the characters stay skeletal.
//
//   const secondary = await createSecondary(renderer, cast)
//   secondary?.step(dt, { fabric, soft, muscle, damping })   // before render

import { Matrix4, Vector3, type Material, type MeshPhysicalMaterial, type MeshStandardMaterial, type SkinnedMesh } from 'three';
import { MeshPhysicalNodeMaterial, MeshStandardNodeMaterial, StorageBufferAttribute, type WebGPURenderer } from 'three/webgpu';
import {
  Fn, cross, dot, float, length, max, min, modelWorldMatrixInverse, normalLocal, normalize, positionLocal, storage, uint, userData, vec3, vec4, vertexIndex,
} from 'three/tsl';
import type { Actor } from '../world/actor.ts';
import { capsuleShape, type CapsuleShape, type CharacterCage, type CharacterSource } from './cage.ts';
import type { Prepared } from './prepare.ts';
import { CapsuleList } from './capsules.ts';
import { ClothWorld, type ClothEntry, type ClothParams } from './cloth.ts';
import { createGpuSim, type GpuSim, type Phase } from './cloth-device.ts';
import { effortsOf } from './effort.ts';
import { C, REGIONS, TissueWorld, type Region } from './tissue.ts';
import { readCharacter, type LoadedCharacter } from './source.ts';
import { BONE_COUNT } from './skeleton.ts';

export interface SecondaryControls {
  /** 0 = skinned fit, 1 = the full range of each garment. The page starts at .3. */
  fabric: number;
  /** Soft tissue secondary motion, 0..2. The page starts at .4. */
  soft: number;
  /** Muscle bulge with effort, 0..2. */
  muscle: number;
  /** Damping of both, 0.5..2. */
  damping: number;
}

export interface SecondaryOptions {
  /** Record GPU time of the compute pass (needs the timestamp-query feature). */
  profile?: boolean;
  /** Solver settings to try; the defaults are CLOTH_PARAMS. */
  cloth?: Partial<ClothParams>;
}

export interface CageStats {
  character: string;
  slot: string;
  vertices: number;
  free: number;
  maxDistance: number;
  renderVertices: number;
}

export interface SecondaryReadback {
  /** Per character-local cage vertex, all characters in order; stride 4. */
  positions: Float32Array;
  /** Skinned fit without tissue motion, stride 4. */
  skinned: Float32Array;
  /** Skinned fit with tissue and muscle motion (the cloth target), stride 4. */
  target: Float32Array;
  /** Tissue control displacement, stride 4. */
  tissue: Float32Array;
  /** What the vertex stage reads, stride 16: skinned position, offset, skinned normal, simulated normal. */
  record: Float32Array;
}

export interface SecondaryStats {
  cages: CageStats[];
  /** Load-time preparation, milliseconds: in all, and of that the part spent in workers. */
  buildMs: number;
  preparedMs: number;
  controlPoints: number;
  vertices: number;
  constraints: number;
  renderVertices: number;
  /** Compute dispatches and substeps of the last frame. */
  dispatches: number;
  substeps: number;
  /** Bytes the CPU writes to the GPU per frame. */
  uploadBytes: number;
  /** Bytes of GPU buffers this owns. */
  bufferBytes: number;
  /** Smoothed CPU milliseconds of step(). */
  cpuMs: number;
  /** Smoothed GPU milliseconds per compute phase; empty unless created with profile. */
  gpuMs: Partial<Record<Phase, number>>;
}

export interface Secondary {
  step(dt: number, controls: SecondaryControls): void;
  /** Surface response to a landed strike, as returned by strikeTouch. */
  impact(target: Actor, hit: { hit: { point: Vector3; capsule: { bone: string } }; impulse: Vector3; blocked: boolean }): void;
  reset(): void;
  /** GPU read back for verification pages; play never calls it. */
  readback(): Promise<SecondaryReadback>;
  dispose(): void;
  readonly stats: SecondaryStats;
  /** For verification pages only. */
  readonly debug: { world: ClothWorld; tissue: TissueWorld; cages: CharacterCage[]; characters: LoadedCharacter[] };
}

// The DOM typings carry the WebGPU interfaces but not their flag objects.
declare const GPUBufferUsage: Record<'COPY_DST' | 'MAP_READ', number>;
declare const GPUMapMode: { READ: number };

const BLANK = new Matrix4();
/** Prepare one character in its own worker, so loading does not stall the page. */
function prepareOffThread(source: CharacterSource): Promise<Prepared> {
  return new Promise((resolve, reject) => {
    const worker = new Worker(new URL('./prepare.worker.ts', import.meta.url), { type: 'module' });
    const done = () => worker.terminate();
    worker.onmessage = (event: MessageEvent<Prepared>) => { done(); resolve(event.data); };
    worker.onerror = (event) => { done(); reject(new Error(`preparing ${source.name} failed: ${event.message}`)); };
    worker.postMessage(source);
  });
}

/** Longest frame that is simulated; anything longer snaps to the skinned fit. */
const MAX_FRAME = 0.12;

export async function createSecondary(renderer: WebGPURenderer, cast: Actor[], options: SecondaryOptions = {}): Promise<Secondary | null> {
  const backend = renderer.backend as unknown as {
    isWebGPUBackend?: boolean;
    device?: GPUDevice;
    createStorageAttribute(a: StorageBufferAttribute): void;
    destroyAttribute(a: StorageBufferAttribute): void;
    get(a: StorageBufferAttribute): { buffer?: GPUBuffer };
  };
  const device = backend.device;
  if (!backend.isWebGPUBackend || !device || !cast.length) return null;
  const started = performance.now();

  const characters = cast.map((actor) => readCharacter(actor.name, actor.root));
  let bodies: Prepared[];
  try {
    bodies = await Promise.all(characters.map((c) => prepareOffThread(c.source)));
  } catch (error) {
    console.error('secondary motion unavailable', error);
    return null;
  }
  const cages = bodies.map((b) => b.cage);
  const preparedMs = performance.now() - started;
  const tissue = new TissueWorld(cast.length, bodies.map((b, character) => ({ body: b.body, character })));
  tissue.bodies.forEach((entry, i) => {
    for (let c = 0; c < entry.body.count; c++) tissue.ctrl.f[(entry.ctrlOffset + c) * C.stride + C.e + 2] *= bodies[i].profile[c];
  });
  const flex = tissue.bodies.map((e) => Object.fromEntries(REGIONS.map((r) => [r, e.body.presets[r].flex])) as Record<Region, number>);

  const entries: ClothEntry[] = [];
  cages.forEach((cage, character) => {
    const body = bodies[character].body;
    cage.cages.forEach((c, k) => {
      const from = 4 * cage.offsets[k], to = from + 4 * c.garment.count;
      entries.push({
        garment: c.garment, character, shape: c.shape, gravity: c.gravity,
        link: { ids: body.ctrlIds.slice(from, to), weights: body.ctrlWeights.slice(from, to) },
      });
    });
  });

  // Capsules fitted to each build, held in the bind frame and moved by their bone.
  const shapes: CapsuleShape[][] = cages.map((cage, i) => cage.capsules.map((s) => capsuleShape(characters[i].source.bindWorld, s)));
  const perCharacter = shapes[0].length;
  const world = new ClothWorld(cast.length, entries, { capsulesPerCharacter: perCharacter, ...options.cloth },
    tissue.bodies.map((b) => b.ctrlOffset), perCharacter * cast.length);
  const capsules = new CapsuleList(perCharacter * cast.length);

  // ---- GPU buffers shared between the simulation and the vertex stage.
  const offsets: number[] = [];
  cages.reduce((n, cage) => { offsets.push(n); return n + cage.count; }, 0);
  const outAttribute = new StorageBufferAttribute(4 * world.count, 4);
  backend.createStorageAttribute(outAttribute);

  let renderVertices = 0;
  for (const c of characters) for (const m of c.meshes) renderVertices += m.geometry.getAttribute('position').count;
  const bindData = new Float32Array(8 * renderVertices);
  const bindAttribute = new StorageBufferAttribute(bindData, 4);
  const bases = new Map<SkinnedMesh, number>();
  let base = 0;
  characters.forEach((character, i) => {
    character.meshes.forEach((mesh, p) => {
      const binding = cages[i].bindings[p];
      const n = mesh.geometry.getAttribute('position').count;
      for (let v = 0; v < n; v++) {
        for (let k = 0; k < 4; k++) {
          bindData[8 * (base + v) + k] = offsets[i] + binding.ids[4 * v + k];
          bindData[8 * (base + v) + 4 + k] = binding.weights[4 * v + k];
        }
      }
      bases.set(mesh, base);
      base += n;
    });
  });

  // three releases these only when the renderer is disposed, so do it here.
  const release = (attribute: StorageBufferAttribute) => {
    const attributes = (renderer as unknown as { _attributes?: { delete(a: StorageBufferAttribute): unknown } })._attributes;
    if (!attributes?.delete(attribute) && backend.get(attribute).buffer) backend.destroyAttribute(attribute);
  };
  const outBuffer = backend.get(outAttribute).buffer!;
  let sim: GpuSim;
  try {
    sim = await createGpuSim(device, world, tissue, outBuffer, options.profile);
  } catch (error) {
    release(outAttribute);
    console.error('secondary motion unavailable', error);
    return null;
  }

  // ---- vertex stage
  const bind = storage(bindAttribute, 'vec4').toReadOnly();
  const out = storage(outAttribute, 'vec4').toReadOnly();
  const deform = Fn(() => {
    const at = (userData('secondaryBase', 'uint') as unknown as ReturnType<typeof uint>).add(vertexIndex).mul(uint(2)).toVar();
    const ids = bind.element(at).toVar();
    const w = bind.element(at.add(uint(1))).toVar();
    const i0 = uint(ids.x).mul(uint(4)).toVar(), i1 = uint(ids.y).mul(uint(4)).toVar();
    const i2 = uint(ids.z).mul(uint(4)).toVar(), i3 = uint(ids.w).mul(uint(4)).toVar();
    const read = (k: number) => out.element(i0.add(uint(k))).xyz.mul(w.x)
      .add(out.element(i1.add(uint(k))).xyz.mul(w.y))
      .add(out.element(i2.add(uint(k))).xyz.mul(w.z))
      .add(out.element(i3.add(uint(k))).xyz.mul(w.w));
    const total = w.x.add(w.y).add(w.z).add(w.w).toVar();
    const toLocal = modelWorldMatrixInverse;
    const skinned = toLocal.mul(vec4(read(0).div(max(total, float(1e-4))), 1)).xyz.toVar();
    const offset = toLocal.mul(vec4(read(1), 0)).xyz.toVar();
    // Turn the detail offset and the normal with the cage surface.
    const tiny = vec3(0, 0, 1e-6);
    const from = normalize(toLocal.mul(vec4(read(2), 0)).xyz.add(tiny)).toVar();
    const to = normalize(toLocal.mul(vec4(read(3), 0)).xyz.add(tiny)).toVar();
    const axis = cross(from, to).toVar();
    const cosine = dot(from, to).toVar();
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const turn = (v: any) => v.mul(cosine).add(cross(axis, v))
      .add(axis.mul(dot(axis, v).div(max(cosine.add(1), float(0.2)))));
    // A garment keeps its own skinned shape and adds what the cage moved. Only
    // the small standoff of trim from the cage turns with it; the bound keeps a
    // pose the simulation has not seen from being amplified.
    const standoff = positionLocal.sub(skinned).toVar();
    const h = standoff.mul(min(float(1), float(0.035).div(max(length(standoff), float(1e-5))))).toVar();
    const rotated = turn(h).sub(h).mul(total);

    // Before the first step() the record is still zeroed (no skinned normal):
    // draw the plain skinned mesh until the simulation has written it.
    const follows = total.greaterThan(float(0.001)).and(length(read(2)).greaterThan(float(0.001))).toVar();
    normalLocal.assign(normalLocal.add(turn(normalLocal).sub(normalLocal).mul(total)));
    return follows.select(positionLocal.add(offset).add(rotated), positionLocal);
  });

  const materials = new Map<Material, MeshStandardNodeMaterial>();
  const originals = new Map<SkinnedMesh, SkinnedMesh['material']>();
  for (const [mesh, start] of bases) {
    const original = (Array.isArray(mesh.material) ? mesh.material[0] : mesh.material) as MeshStandardMaterial;
    let material = materials.get(original);
    if (!material) {
      const physical = (original as unknown as MeshPhysicalMaterial).isMeshPhysicalMaterial;
      material = physical ? new MeshPhysicalNodeMaterial() : new MeshStandardNodeMaterial();
      material.copy(original as MeshPhysicalMaterial);
      material.positionNode = deform();
      materials.set(original, material);
    }
    originals.set(mesh, mesh.material);
    mesh.userData.secondaryBase = start;
    mesh.material = material;
  }

  // ---- per frame
  const skin = new Matrix4();
  const skins = new Float32Array(BONE_COUNT * 16);
  const a = new Vector3(), b = new Vector3();
  let fresh = true;
  let time = 0;
  let cpuMs = 0;

  function step(dt: number, controls: SecondaryControls) {
    if (!(dt > 0)) return;
    const began = performance.now();
    // A long gap (tab switch, a stall) restarts from the skinned fit. Shorter
    // frames are simulated in full, because the bones moved that far.
    if (fresh || dt > MAX_FRAME) { world.reset(); tissue.reset(); fresh = false; }
    const h = Math.min(dt, MAX_FRAME);
    time += h;
    const fabric = Math.max(0, controls.fabric), soft = Math.max(0, controls.soft), muscle = Math.max(0, controls.muscle);
    const damping = Math.max(0.1, controls.damping);
    world.fabric = fabric;
    world.dampingScale = damping;
    // A light gusting breeze off the water.
    const gust = fabric * (0.55 + 0.45 * Math.sin(time * 1.7) * Math.sin(time * 0.43 + 1));
    world.params.wind = [0.9 * gust, 0.12 * gust * Math.sin(time * 3.1), 0.5 * gust];
    // Past 1 the motion also takes longer to settle.
    tissue.dampingScale = damping / Math.sqrt(Math.max(1, soft));
    tissue.travelScale = soft;

    capsules.clear();
    cast.forEach((actor, i) => {
      const { bones, inverses } = characters[i];
      for (let j = 0; j < BONE_COUNT; j++) skin.multiplyMatrices(bones[j]?.matrixWorld ?? BLANK, inverses[j]).toArray(skins, 16 * j);
      world.setBones(i, skins);
      for (const shape of shapes[i]) {
        skin.fromArray(skins, 16 * shape.bone);
        a.fromArray(shape.a).applyMatrix4(skin);
        b.fromArray(shape.b).applyMatrix4(skin);
        capsules.add(a.x, a.y, a.z, shape.ra, b.x, b.y, b.z, shape.rb);
      }
      for (const region of REGIONS) {
        tissue.setGain(i, region, soft);
        tissue.bodies[i].body.presets[region].flex = flex[i][region] * muscle;
      }
      effortsOf(actor, (region, side, value) => tissue.setEffort(i, region, side, value));
    });
    world.setCapsules(capsules);
    sim.step(h);
    const ms = performance.now() - began;
    cpuMs = cpuMs ? cpuMs * 0.95 + ms * 0.05 : ms;
  }

  async function read(buffer: GPUBuffer): Promise<Float32Array> {
    const staging = device!.createBuffer({ size: buffer.size, usage: GPUBufferUsage.COPY_DST | GPUBufferUsage.MAP_READ });
    const encoder = device!.createCommandEncoder();
    encoder.copyBufferToBuffer(buffer, 0, staging, 0, buffer.size);
    device!.queue.submit([encoder.finish()]);
    await staging.mapAsync(GPUMapMode.READ);
    const data = new Float32Array(staging.getMappedRange().slice(0));
    staging.unmap();
    staging.destroy();
    return data;
  }

  const cageStats: CageStats[] = cages.flatMap((cage, i) => cage.cages.map((c) => ({
    character: cage.name,
    slot: c.slot,
    vertices: c.garment.count,
    free: c.garment.invMass.reduce((n, w) => n + (w > 0 ? 1 : 0), 0),
    maxDistance: Math.max(0, ...c.garment.maxDistance),
    renderVertices: characters[i].source.parts.filter((p) => p.slot === c.slot).reduce((n, p) => n + p.positions.length / 3, 0),
  })));
  const buildMs = performance.now() - started;

  return {
    step,
    impact(target, strike) {
      const i = cast.indexOf(target);
      if (i < 0) return;
      // Strike impulses are sized for the joint springs; the surface takes a share.
      const push = strike.impulse.clone().multiplyScalar(strike.blocked ? 0.06 : 0.2);
      tissue.impact(i, strike.hit.capsule.bone, strike.hit.point.toArray(), push.toArray(), 0.16);
    },
    reset() { fresh = true; },
    async readback() {
      const [positions, targets, displacement, record] = await Promise.all([read(sim.positions), read(sim.targets), read(sim.disp), read(outBuffer)]);
      const skinned = new Float32Array(4 * world.count), target = new Float32Array(4 * world.count);
      const stride = targets.length / world.count;
      for (let v = 0; v < world.count; v++) {
        skinned.set(record.subarray(16 * v, 16 * v + 4), 4 * v);
        target.set(targets.subarray(stride * v + 4, stride * v + 8), 4 * v);
      }
      return { positions, skinned, target, tissue: displacement, record };
    },
    dispose() {
      for (const [mesh, material] of originals) {
        mesh.material = material;
        delete mesh.userData.secondaryBase;
        delete mesh.userData.secondaryLoose;
      }
      for (const material of materials.values()) material.dispose();
      sim.dispose();
      release(outAttribute);
      release(bindAttribute);
    },
    get stats() {
      return {
        cages: cageStats, buildMs, preparedMs, controlPoints: tissue.count, vertices: world.count,
        constraints: world.constraints, renderVertices, cpuMs, ...sim.stats,
        bufferBytes: sim.stats.bufferBytes + outAttribute.array.byteLength + bindData.byteLength,
      };
    },
    debug: { world, tissue, cages, characters },
  };
}
