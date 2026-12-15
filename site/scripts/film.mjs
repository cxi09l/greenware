// Stage a pair of reviewed camera cuts. Never copy the source movies into public/.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { mkdir, mkdtemp, readFile, rename, writeFile } from 'node:fs/promises'
import { join } from 'node:path'

const [wide, tall] = process.argv.slice(2)
assert(wide && tall, 'Usage: node scripts/film.mjs LANDSCAPE_MP4 PORTRAIT_MP4')
await mkdir('.local', { recursive: true })
await mkdir('public/film', { recursive: true })
const stage = await mkdtemp('.local/reel-')

function inspect(file, w, h) {
  const {streams} = JSON.parse(execFileSync('ffprobe', ['-v','error','-of','json','-show_streams',file]))
  const videos = streams.filter(s => s.codec_type === 'video')
  const audio = streams.filter(s => s.codec_type === 'audio')
  assert.equal(streams.length, 2)
  assert.equal(videos.length, 1)
  assert.equal(audio.length, 1)
  const [v] = videos, [a] = audio
  assert(v.width === w && v.height === h && v.r_frame_rate === '24/1' && v.codec_name === 'h264')
  assert(a.codec_name === 'aac' && a.sample_rate === '48000' && a.channels === 2)
  assert(Math.abs(+v.duration - +a.duration) < .03 && Math.abs(+v.nb_frames - +v.duration * 24) < .01)
  return +v.nb_frames
}

async function encode(aspect, input, w, h) {
  const frames = inspect(input, w, h)
  const rate = Math.min(9600, Math.floor(23 * 1024 * 1024 * 8 / (frames/24) / 1000) - 320)
  assert(rate >= 1800, 'Make a shorter edit for web delivery')
  const output = join(stage, aspect + '.mp4')
  const flags = ['-nostdin','-loglevel','error','-threads','3','-i',input,'-map','0:v:0',
    '-map_metadata','-1','-map_chapters','-1','-c:v','libx264','-preset','slow','-threads','5',
    '-pix_fmt','yuv420p','-profile:v','high','-g','48','-b:v',rate+'k','-passlogfile',join(stage,aspect)]
  execFileSync('ffmpeg',[...flags,'-pass','1','-an','-f','null','-'])
  execFileSync('ffmpeg',[...flags,'-pass','2','-map','0:a:0','-c:a','copy','-movflags','+faststart',output])
  assert.equal(inspect(output, w, h), frames)
  const data = await readFile(output)
  assert(data.length < 25 * 1024 * 1024)
  const sha256 = createHash('sha256').update(data).digest('hex')
  const file = 'greenware-' + aspect + '-' + sha256.slice(0,12) + '.mp4'
  await writeFile(join('public/film',file),data)
  console.log(file, frames, data.length)
  return {file, sha256, frames}
}

const landscape = await encode('wide', wide, 1920, 1080)
const portrait = await encode('tall', tall, 1080, 1920)
assert.equal(landscape.frames, portrait.frames)
const temp = join(stage, 'film.json')
await writeFile(temp,JSON.stringify({landscape, portrait},null,2)+'\n')
await rename(temp, '.local/film.json')
