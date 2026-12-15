// Stage only an explicit list of renders. Keep the source paths outside the build.
import { execFileSync } from 'node:child_process'
import { copyFile, mkdir, readFile } from 'node:fs/promises'
import { join, resolve } from 'node:path'

const [marks, hall, berth, actor, seafront, vault] = process.argv.slice(2)
if (!vault || resolve(vault) === resolve(actor)) throw Error('Supply six folders. The last must contain the empty Pump Vault, separate from the character renders.')
const empty = await readFile(join(vault, 'empty-vault.png'))
if (empty.equals(await readFile(join(actor, '0000.png')))) throw Error('Empty vault duplicates the opening character frame.')
function webp(src, dest, width, quality = 91) {
  execFileSync('ffmpeg', ['-nostdin', '-loglevel', 'error', '-y', '-threads', '2',
    '-i', src, '-vf', `scale='min(${width},iw)':-1:flags=lanczos`,
    '-c:v', 'libwebp', '-compression_level', '5', '-quality', String(quality), '-frames:v', '1', dest])
}
await mkdir('public/identity', { recursive: true })
await mkdir('public/stills', { recursive: true })
await copyFile(join(marks, 'icon.svg'), 'public/identity/sprout.svg')
webp(join(marks, 'metal.png'), 'public/identity/sprout.webp', 136, 98)
for (const [name, [dir, stem, sizes]] of Object.entries({
  tides: [hall, 'cover', [800, 1600, 2304]],
  aurelian: [berth, 'shot0', [800, 1600]],
  bane: [actor, '0000', [800, 1600]],
  gate: [berth, 'shot4', [960]],
  pump: [vault, 'empty-vault', [960]],
  clock: [hall, 'detail', [960]],
  port: [seafront, 'south', [960]],
})) {
  for (const w of sizes) webp(join(dir, stem+'.png'), `public/stills/${name}-${w}.webp`, w, w > 960 ? 91 : 86)
}
await import('./notices.mjs')
