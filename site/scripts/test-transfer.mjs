// node scripts/test-transfer.mjs [--models] on Node 24, with no browser or network.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import { gunzipSync } from 'node:zlib'
import { gzipModel } from './transfer.mjs'
import { readBytes } from '../src/transfer.ts'

const hash = data => createHash('sha256').update(data).digest('hex')
const source = readFileSync(new URL('../src/transfer.ts', import.meta.url), 'utf8')
const devCode = 'import.meta.env = { DEV: true }\n' + stripTypeScriptTypes(source)
const dev = await import('data:text/javascript;base64,' + Buffer.from(devCode).toString('base64'))

const json = Buffer.from('{"asset":{"version":"2.0"}} ')
const raw = Buffer.alloc(20 + json.length)
raw.write('glTF')
raw.writeUInt32LE(2, 4)
raw.writeUInt32LE(raw.length, 8)
raw.writeUInt32LE(json.length, 12)
raw.write('JSON', 16)
json.copy(raw, 20)
const packed = gzipModel(raw)
assert.deepEqual(gunzipSync(packed), raw)
assert.deepEqual(gzipModel(raw), packed)
assert.throws(() => gzipModel(raw.subarray(0, -1)), /GLB/)
assert.throws(() => gzipModel(Buffer.alloc(raw.length)), /GLB/)
const sha256 = hash(raw)
const model = {file: 'test-' + sha256.slice(0, 12) + '.glb', bytes: raw.length, sha256}
const url = '/models/' + model.file
const gz = url + '.gz'

// The first four bytes of a response can arrive in four different chunks.
function split(data, headers) {
  let at = 0
  return new Response(new ReadableStream({
    pull(controller) {
      if (at >= data.length) return controller.close()
      const next = at + (at < 4 ? 1 : 8192)
      controller.enqueue(data.subarray(at, next))
      at = next
    },
  }), {headers})
}

async function request(respond, paths, {asset = model, rawBytes = raw, read = readBytes,
    error, controller = new AbortController(), abortOnProgress = false} = {}) {
  const calls = []
  const signal = controller.signal
  let received = 0
  globalThis.fetch = async (path, options) => {
    calls.push(path)
    assert.equal(options.signal, signal)
    return respond(path)
  }
  const task = read(asset, signal, n => {
    assert(n >= received && n <= asset.bytes)
    received = n
    if (abortOnProgress) controller.abort()
  })
  if (error) await assert.rejects(task, error)
  else {
    assert.deepEqual(Buffer.from(await task), rawBytes)
    assert.equal(received, rawBytes.length)
  }
  assert.deepEqual(calls, paths)
}

const originalFetch = globalThis.fetch
const Decoder = globalThis.DecompressionStream
try {
  await request(() => split(packed), [gz])
  await request(() => split(raw, {'Content-Encoding': 'gzip'}), [gz])
  await request(() => split(raw), [url], {read: dev.readBytes, asset: {...model, sha256: undefined}})
  for (const missing of [() => new Response(null, {status: 404}), () => new Response('<html>'),
    () => { throw new TypeError('offline') }])
    await request(path => path === gz ? missing() : split(raw), [gz, url])
  await request(() => new Response(null, {status: 404}), [gz, url], {error: /unavailable/})
  globalThis.DecompressionStream = undefined
  await request(() => split(raw), [url])
  globalThis.DecompressionStream = Decoder
  for (const invalid of [{file: '../' + model.file}, {file: model.file + '?query'}, {file: [model.file]},
    {bytes: -1}, {bytes: 42.5}, {bytes: 25 * 1024 * 1024}, {sha256: undefined}, {sha256: 'f'.repeat(64)}])
    await request(() => split(raw), [], {asset: {...model, ...invalid}, error: /Invalid model/})

  // Never fetch the complete GLB twice on a late transfer or integrity failure.
  const altered = Buffer.from(raw)
  altered[altered.length - 1] ^= 1
  await request(() => split(gzipModel(altered)), [gz], {error: /digest mismatch/})
  await request(path => path === gz ? new Response(null, {status: 404}) : split(altered),
    [gz, url], {error: /digest mismatch/})
  const wrongVersion = Buffer.from(raw)
  wrongVersion.writeUInt32LE(1, 4)
  await request(() => split(wrongVersion), [gz], {error: /Invalid or incomplete/})
  await request(() => split(packed), [gz], {asset: {...model, sha256: sha256.slice(0, 12) + 'f'.repeat(52)},
    error: /digest mismatch/})
  await request(() => split(packed.subarray(0, -3)), [gz], {error: Error})
  await request(() => split(Buffer.concat([raw, raw])), [gz], {error: /exceeds/})
  await request(() => split(raw.subarray(0, -1)), [gz], {error: /incomplete/})
  const controller = new AbortController()
  controller.abort()
  await request(() => split(raw), [], {controller, error: {name: 'AbortError'}})
  await request(() => split(packed), [gz], {abortOnProgress: true, error: {name: 'AbortError'}})
  console.log('Transfer, fallback, progress, cancellation and integrity checks passed.')

  if (process.argv.includes('--models')) {
    let total = 0, transferred = 0
    for (const id of ['tides', 'vault', 'dock', 'figure', 'aurelian', 'sparse']) {
      const path = new URL('../src/data/' + id + '.model.json', import.meta.url)
      const asset = JSON.parse(readFileSync(path, 'utf8'))
      assert.match(asset.sha256, /^[0-9a-f]{64}$/)
      assert.equal(asset.file, id + '-' + asset.sha256.slice(0, 12) + '.glb')
      const data = readFileSync(new URL('../public/models/' + asset.file, import.meta.url))
      assert.equal(hash(data), asset.sha256)
      const body = gzipModel(data)
      await request(() => split(body), ['/models/' + asset.file + '.gz'], {asset, rawBytes: data})
      console.log(asset.file, data.length, '->', body.length)
      total += data.length
      transferred += body.length
    }
    console.log('All staged hashes and decoded bytes verified.', total, '->', transferred)
  }
} finally {
  globalThis.fetch = originalFetch
  globalThis.DecompressionStream = Decoder
}
