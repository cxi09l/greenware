// GPU runner for soft tissue and cloth. It owns the simulation buffers; the
// only per frame uploads are two small uniform blocks (control inputs), bone
// matrices and collision capsules. Nothing is read back unless profiling asks
// for timestamps.

import type { ClothWorld, Kernel } from './cloth.ts'
import { CLOTH_WGSL } from './cloth.wgsl.ts'
import { CLOTH_TARGET, WORKGROUP, asUint, words } from './layout.ts'
import type { TissueWorld } from './tissue.ts'
import { TISSUE_WGSL } from './tissue.wgsl.ts'

/** Bindings each cloth kernel statically uses (auto layouts reject extras). */
const bindings: Record<Kernel, readonly number[]> = {
  skin: [0, 2, 3, 4, 5, 8, 10],
  lengths: [1, 3, 6, 7, 15],
  predict: [0, 1, 2, 3, 4, 5, 6],
  relax: [0, 1, 2, 4, 5, 6, 7, 15, 16],
  project: [0, 1, 2, 3, 4, 5, 6, 9],
  smooth_offsets: [1, 2, 3, 4, 5, 6, 15, 16],
  normals: [0, 3, 4, 13, 14],
}

/** Groups that are timed separately when profiling. */
export const PHASES = ['tissue', 'skin', 'lengths', 'predict', 'relax', 'project', 'smooth_offsets', 'normals'] as const
export type Phase = typeof PHASES[number]
const MAX_PASSES = 64

type Usage = Record<'STORAGE' | 'COPY_DST' | 'COPY_SRC' | 'UNIFORM' | 'MAP_READ' | 'QUERY_RESOLVE', number>
const usageOf = () => (globalThis as typeof globalThis & { GPUBufferUsage: Usage }).GPUBufferUsage
declare const GPUMapMode: { READ: number }

export interface GpuSimStats {
  /** Compute dispatches of the last frame. */
  dispatches: number
  substeps: number
  /** Bytes written from the CPU each frame. */
  uploadBytes: number
  /** Bytes of simulation buffers this runner allocated. */
  bufferBytes: number
  /** Smoothed GPU milliseconds per phase (profiling only). */
  gpuMs: Partial<Record<Phase, number>>
}

export interface GpuSim {
  readonly positions: GPUBuffer
  readonly disp: GPUBuffer
  /** Per vertex ClothTarget records, for verification read back. */
  readonly targets: GPUBuffer
  readonly stats: GpuSimStats
  /** Upload this frame's inputs, simulate and submit. */
  step(dt: number): void
  dispose(): void
}

export async function createGpuSim(
  device: GPUDevice, world: ClothWorld, tissue: TissueWorld, out: GPUBuffer, profile = false,
): Promise<GpuSim> {
  const usage = usageOf()
  const owned: GPUBuffer[] = []
  const storage = usage.STORAGE | usage.COPY_DST | usage.COPY_SRC
  const uniform = usage.UNIFORM | usage.COPY_DST
  let bufferBytes = 0

  function upload(buffer: GPUBuffer, data: ArrayBuffer | ArrayBufferView) {
    const bytes = data instanceof ArrayBuffer ? new Uint8Array(data) : new Uint8Array(data.buffer, data.byteOffset, data.byteLength)
    device.queue.writeBuffer(buffer, 0, bytes as Uint8Array<ArrayBuffer>)
  }
  function allocate(size: number, flags: number = storage) {
    const buffer = device.createBuffer({ size: Math.max(16, Math.ceil(size / 16) * 16), usage: flags })
    owned.push(buffer)
    bufferBytes += buffer.size
    return buffer
  }
  function create(data: ArrayBuffer | ArrayBufferView, flags: number = storage) {
    const buffer = allocate(data.byteLength, flags)
    if (data.byteLength) upload(buffer, data)
    return buffer
  }

  const n = Math.max(1, world.count), controls = Math.max(1, tissue.count)
  const bones = create(world.bones)
  const disp = allocate(controls * 16)

  // Soft tissue.
  const tframe = create(tissue.frame.bytes, uniform)
  const ctrl = create(tissue.ctrl.bytes)
  const cedges = create(tissue.cedges)
  const anchors = allocate(tissue.anchorBytes)
  const stateA = allocate(tissue.stateBytes)
  const stateB = allocate(tissue.stateBytes)

  // Cloth.
  const positions = allocate(n * 16)
  const scratch = allocate(n * 16)
  const targets = allocate(n * words(CLOTH_TARGET) * 4)
  const frame = create(world.frame.bytes, uniform)
  const caps = create(world.caps)
  const buffers: (GPUBuffer | null)[] = []
  buffers[0] = frame
  buffers[2] = create(world.vert.bytes)
  buffers[3] = targets
  buffers[4] = positions
  buffers[5] = allocate(n * 16)
  buffers[8] = bones
  buffers[9] = caps
  buffers[6] = create(world.active)
  buffers[7] = allocate(world.nbr.length * 2)
  buffers[10] = disp
  buffers[13] = create(world.nadj)
  buffers[14] = out
  buffers[15] = create(world.nbr)
  buffers[16] = scratch

  const release = () => { for (const buffer of owned) buffer.destroy() }
  try {
    const clothModule = device.createShaderModule({ code: CLOTH_WGSL })
    const tissueModule = device.createShaderModule({ code: TISSUE_WGSL })
    const compile = (module: GPUShaderModule, entryPoint: string) =>
      device.createComputePipelineAsync({ layout: 'auto', compute: { module, entryPoint } })
    const kernels = Object.keys(bindings) as Kernel[]
    const cloth = new Map(await Promise.all(kernels.map(async (k) => [k, await compile(clothModule, k)] as const)))
    const [anchor, integrate, integrateHit, finish] = await Promise.all(
      ['anchor', 'integrate', 'integrate_hit', 'finish'].map((k) => compile(tissueModule, k)))

    const group = (pipeline: GPUComputePipeline, entries: [number, GPUBuffer][]) => device.createBindGroup({
      layout: pipeline.getBindGroupLayout(0), entries: entries.map(([binding, buffer]) => ({ binding, resource: { buffer } })),
    })
    const anchorGroup = group(anchor, [[0, tframe], [1, ctrl], [3, anchors], [6, bones]])
    const integrateBindings = (from: GPUBuffer, to: GPUBuffer): [number, GPUBuffer][] => [[0, tframe], [1, ctrl], [2, cedges], [3, anchors], [4, from], [5, to]]
    const hitGroup = group(integrateHit, integrateBindings(stateA, stateB))
    const backGroup = group(integrate, integrateBindings(stateB, stateA))
    const forthGroup = group(integrate, integrateBindings(stateA, stateB))
    const finishGroup = group(finish, [[0, tframe], [1, ctrl], [3, anchors], [4, stateA], [7, disp]])

    // Dispatch uniforms never change, so each distinct one is made once.
    const slots = new Map<string, GPUBuffer>()
    const groups = new Map<string, GPUBindGroup>()
    const plans = new Map<number, { phase: Phase, pipeline: GPUComputePipeline, bindGroup: GPUBindGroup, size: number }[]>()
    function plan(substeps: number) {
      let commands = plans.get(substeps)
      if (commands) return commands
      commands = world.schedule(substeps).map((d) => {
        const values = [d.slot, 0, d.count, asUint(d.weight)]
        const key = `${d.kernel}:${values.join()}`
        const pipeline = cloth.get(d.kernel)!
        let bindGroup = groups.get(key)
        if (!bindGroup) {
          let slot = slots.get(values.join())
          if (bindings[d.kernel].includes(1) && !slot) slots.set(values.join(), slot = create(new Uint32Array(values), uniform))
          // Odd ping-pong passes read the scratch buffer and write positions back.
          const swapped = (d.kernel === 'relax' || d.kernel === 'smooth_offsets') && d.slot % 2 === 1
          groups.set(key, bindGroup = group(pipeline, bindings[d.kernel].map((b) => [b,
            b === 1 ? slot! : swapped && b === 4 ? scratch : swapped && b === 16 ? positions : buffers[b]!])))
        }
        return { phase: d.kernel, pipeline, bindGroup, size: Math.ceil(d.count / WORKGROUP) }
      })
      plans.set(substeps, commands)
      return commands
    }

    // Optional timestamps: each run of one phase gets its own pass.
    let queries: GPUQuerySet | null = null, resolve: GPUBuffer | null = null, mapped: GPUBuffer | null = null, mapping = false
    if (profile && device.features.has('timestamp-query')) {
      queries = device.createQuerySet({ type: 'timestamp', count: 2 * MAX_PASSES })
      resolve = device.createBuffer({ size: 16 * MAX_PASSES, usage: usage.QUERY_RESOLVE | usage.COPY_SRC })
      mapped = device.createBuffer({ size: 16 * MAX_PASSES, usage: usage.COPY_DST | usage.MAP_READ })
    }

    const stats: GpuSimStats = { dispatches: 0, substeps: 0, uploadBytes: 0, bufferBytes: 0, gpuMs: {} }
    const tissueGroups = Math.ceil(tissue.count / WORKGROUP)

    return {
      positions,
      disp,
      targets,
      get stats() { stats.bufferBytes = bufferBytes; return stats },
      step(dt) {
        tissue.beginFrame(dt)
        const substeps = world.beginFrame(dt)
        upload(tframe, tissue.frame.bytes)
        upload(frame, world.frame.bytes)
        upload(bones, world.bones)
        upload(caps, world.caps)
        stats.uploadBytes = tissue.frame.bytes.byteLength + world.frame.bytes.byteLength + world.bones.byteLength + world.caps.byteLength

        const commands = plan(substeps)
        const timed = queries && !mapping
        const encoder = device.createCommandEncoder()
        const passes: Phase[] = []
        let pass: GPUComputePassEncoder | null = null
        let dispatches = 0
        const run = (phase: Phase, pipeline: GPUComputePipeline, bindGroup: GPUBindGroup, size: number) => {
          if (!pass || (timed && passes[passes.length - 1] !== phase && passes.length < MAX_PASSES)) {
            pass?.end()
            const at = 2 * passes.length
            passes.push(phase)
            pass = encoder.beginComputePass(timed ? { timestampWrites: { querySet: queries!, beginningOfPassWriteIndex: at, endOfPassWriteIndex: at + 1 } } : {})
          }
          pass.setPipeline(pipeline)
          pass.setBindGroup(0, bindGroup)
          pass.dispatchWorkgroups(size)
          dispatches++
        }
        if (tissueGroups > 0) {
          run('tissue', anchor, anchorGroup, tissueGroups)
          // The substep count is always even, so the result ends in state A.
          run('tissue', integrateHit, hitGroup, tissueGroups)
          for (let s = 1; s < tissue.substeps; s++) run('tissue', integrate, s % 2 ? backGroup : forthGroup, tissueGroups)
          run('tissue', finish, finishGroup, tissueGroups)
        }
        for (const c of commands) run(c.phase, c.pipeline, c.bindGroup, c.size)
        ;(pass as GPUComputePassEncoder | null)?.end()
        if (timed) {
          encoder.resolveQuerySet(queries!, 0, 2 * passes.length, resolve!, 0)
          encoder.copyBufferToBuffer(resolve!, 0, mapped!, 0, 16 * passes.length)
        }
        device.queue.submit([encoder.finish()])
        stats.dispatches = dispatches
        stats.substeps = substeps
        if (timed) {
          mapping = true
          mapped!.mapAsync(GPUMapMode.READ).then(() => {
            const t = new BigUint64Array(mapped!.getMappedRange())
            const sum: Partial<Record<Phase, number>> = {}
            passes.forEach((phase, i) => { sum[phase] = (sum[phase] ?? 0) + Math.max(0, Number(t[2 * i + 1] - t[2 * i]) / 1e6) })
            for (const phase of PHASES) {
              const ms = sum[phase] ?? 0, old = stats.gpuMs[phase]
              stats.gpuMs[phase] = old === undefined ? ms : old * 0.95 + ms * 0.05
            }
            mapped!.unmap()
            mapping = false
          }, () => { mapping = false })
        }
      },
      dispose() {
        release()
        queries?.destroy()
        resolve?.destroy()
        mapped?.destroy()
      },
    }
  } catch (error) {
    release()
    throw error
  }
}
