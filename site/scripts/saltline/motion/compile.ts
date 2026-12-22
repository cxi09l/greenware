/** Compile the hand-keyed motion library for each character.
 *
 *     node scripts/saltline/motion/compile.ts
 *
 * Writes src/saltline/motion/<character>.json. Proportions come from the
 * character's GLB, so feet reach the floor on both figures. */
import { mkdirSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { Quaternion, Vector3 } from 'three'
import { Contact, type ClipData } from '../../../src/saltline/world/clips.ts'
import { index, joints, rig } from '../../../src/saltline/world/rig.ts'
import { skeleton } from '../test/skeleton.ts'
import { encode, type Frame } from './encode.ts'
import { motions, type Motion } from './library.ts'
import { solver } from './solve.ts'
import { styled, styles } from './style.ts'

const up = new Vector3(0, 1, 0)

export function compile(character: 'redline' | 'afterglow') {
  const body = rig(skeleton(character))
  const solve = solver(body)
  const data: ClipData = { version: 2, character, joints: [...joints], clips: {} }
  for (const motion of motions()) data.clips[motion.name] = bake(styled(motion, styles[character]))
  return data

  function bake(m: Motion) {
    const frames = m.loop ? Math.round(m.seconds * m.rate) : Math.round(m.seconds * m.rate) + 1
    const time = (i: number) => m.loop ? i * m.seconds / frames : i * m.seconds / (frames - 1)
    const poses = Array.from({ length: frames }, (_, i) => m.at(time(i)))
    // Lower the pelvis where a planted foot would be out of reach, smoothly.
    const need = poses.map(p => solve.shortfall(p))
    const at = (a: number[], i: number) => a[m.loop ? (i + frames * 8) % frames : Math.max(0, Math.min(frames - 1, i))]
    const span = Math.max(1, Math.round(m.rate * .07))
    const widest = need.map((_, i) => Math.max(...Array.from({ length: 2 * span + 1 }, (_, k) => at(need, i + k - span))))
    const drop = widest.map((_, i) =>
      Array.from({ length: 2 * span + 1 }, (_, k) => at(widest, i + k - span)).reduce((a, b) => a + b, 0) / (2 * span + 1))

    const out = poses.map((p, i): Frame => {
      const t = time(i)
      solve.apply(p, drop[i])
      const turned = p.ry * Math.PI / 180
      const back = new Quaternion().setFromAxisAngle(up, -turned)
      const planted = m.plant?.(t) ?? [true, true]
      const contact = (side: 'l' | 'r', weighted: boolean) => {
        if (!weighted || p[side + '_fy'] >= .004 || p[side + '_fk'] >= .5) return Contact.none
        return p[side + '_fp'] > 4 ? Contact.ball : p[side + '_fp'] < -4 ? Contact.heel : Contact.flat
      }
      return {
        turns: body.turn.map(q => back.clone().multiply(q)),
        pelvis: body.place[index.hips].clone().applyQuaternion(back),
        feet: [contact('l', planted[0]), contact('r', planted[1])],
        fist: p.fist,
        ...(m.travel ? { travel: m.travel(t) * solve.legScale } : {}),
        heading: turned,
      }
    })
    return encode(out, {
      seconds: m.seconds,
      ...(m.loop ? { loop: true } : {}),
      ...(m.stride ? { stride: Math.round(m.stride * solve.legScale * 1000) / 1000 } : {}),
      ...(m.hit ? { hit: m.hit } : {}),
    })
  }
}

const out = fileURLToPath(new URL('../../../src/saltline/motion/', import.meta.url))
mkdirSync(out, { recursive: true })
for (const character of ['redline', 'afterglow'] as const) {
  const data = compile(character)
  const text = JSON.stringify(data)
  writeFileSync(out + character + '.json', text)
  console.log(character, Object.keys(data.clips).length, 'clips', (text.length / 1024).toFixed(0), 'KiB')
}
