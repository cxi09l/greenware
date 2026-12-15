import type { Model } from './works'

const dev = import.meta.env?.DEV === true
const magic = 0x46546c67
type Chunk = Uint8Array<ArrayBuffer>

// Hosts can serve the .gz file as-is or set Content-Encoding, in which case
// fetch already removed the gzip envelope. A missing file may return HTML.
async function compressed(url: string, signal: AbortSignal) {
  if (dev || typeof DecompressionStream === 'undefined') return
  let decoder: DecompressionStream, response: Response
  try {
    decoder = new DecompressionStream('gzip')
    response = await fetch(url + '.gz', {signal})
  } catch {
    signal.throwIfAborted()
    return
  }
  if (response.status !== 200 || !response.body) {
    await response.body?.cancel()
    return
  }
  const reader = response.body.getReader()
  const prefix: Chunk[] = []
  const head = new Uint8Array(4)
  let n = 0
  while (n < head.length) {
    const {done, value} = await reader.read()
    if (done) break
    if (!value.length) continue
    prefix.push(value)
    const part = value.subarray(0, 4 - n)
    head.set(part, n)
    n += part.length
  }
  const gzip = head[0] === 0x1f && head[1] === 0x8b
  if (!gzip && new DataView(head.buffer).getUint32(0, true) !== magic) {
    await reader.cancel()
    return
  }
  // Replay just the sniffed chunks. Keep backpressure through decompression,
  // with no full-size compressed copy or second read of the same payload.
  const source = new ReadableStream<Chunk>({
    async pull(controller) {
      if (prefix.length) return controller.enqueue(prefix.shift()!)
      const chunk = await reader.read()
      if (chunk.done) controller.close()
      else controller.enqueue(chunk.value)
    },
    cancel: reason => reader.cancel(reason),
  })
  return gzip ? source.pipeThrough(decoder, {signal}) : source
}

/** Progress and integrity always refer to the original GLB. After a transfer
 * starts, a broken stream or wrong digest fails without a second download. */
export async function readBytes(model: Model, signal: AbortSignal,
  progress?: (n: number) => void): Promise<ArrayBuffer> {
  signal.throwIfAborted()
  const {file, bytes, sha256} = model
  const match = typeof file === 'string' && /^[a-z][a-z0-9_-]*-([0-9a-f]{12})\.glb$/.exec(file)
  // Enforce the same static-file limit as stage.mjs before allocating.
  if (!match || !Number.isSafeInteger(bytes) || bytes < 20 || bytes >= 25 * 1024 * 1024)
    throw new Error('Invalid model descriptor')
  if ((!dev || sha256 !== undefined) &&
      (typeof sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(sha256) || !sha256.startsWith(match[1])))
    throw new Error('Invalid model digest')
  if (!globalThis.crypto?.subtle) throw new Error('Model verification requires HTTPS or localhost')
  const url = '/models/' + file
  let body = await compressed(url, signal)
  signal.throwIfAborted()
  if (!body) {
    const response = await fetch(url, {signal})
    if (response.status !== 200 || !response.body) {
      await response.body?.cancel()
      throw new Error('Model unavailable ' + file)
    }
    body = response.body
  }
  const data = new Uint8Array(bytes)
  const reader = body.getReader()
  let used = 0
  try {
    for (;;) {
      const {done, value} = await reader.read()
      signal.throwIfAborted()
      if (done) break
      if (value.length > bytes - used) throw new Error('Model exceeds its declared size')
      data.set(value, used)
      used += value.length
      progress?.(used)
      signal.throwIfAborted()
    }
  } catch (error) {
    await reader.cancel().catch(() => {})
    signal.throwIfAborted()
    throw error
  }
  const view = new DataView(data.buffer)
  if (used !== bytes || view.getUint32(0, true) !== magic || view.getUint32(4, true) !== 2 ||
      view.getUint32(8, true) !== bytes) throw new Error('Invalid or incomplete GLB ' + file)
  const hash = await crypto.subtle.digest('SHA-256', data)
  signal.throwIfAborted()
  const hex = Array.from(new Uint8Array(hash), x => x.toString(16).padStart(2, '0')).join('')
  if (sha256 ? hex !== sha256 : !hex.startsWith(match[1])) throw new Error('Model digest mismatch ' + file)
  return data.buffer
}
