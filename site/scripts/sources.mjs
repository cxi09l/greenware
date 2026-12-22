// The program text the example pages show. Mesh data is linked instead: it is long and nobody reads it.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const LONGEST = 256 * 1024

export function displaySources(root = '../examples') {
  const { workshops } = JSON.parse(readFileSync(join(root, 'index.json'), 'utf8'))
  const sources = {}
  for (const [folder, names] of Object.entries(workshops)) {
    for (const name of names.filter(n => n.endsWith('.py'))) {
      if (!/^[\w-]+$/.test(folder) || !/^[\w.-]+\.py$/.test(name)) throw Error('Invalid program path')
      const path = folder + '/' + name, text = readFileSync(join(root, path), 'utf8').replaceAll('\r\n', '\n')
      if (text.length <= LONGEST) sources[path] = text
    }
  }
  return sources
}

/** In the display copy only, make Python's matrix products legible as operators. */
export function spaced(path, text) {
  return path === 'pumpvault/workshop.py'
    ? text.replace(/(parent\.matrix|\b[prn])@(?=self\.matrix|self\.origin|np\.stack)/g, '$1 @ ') : text
}
