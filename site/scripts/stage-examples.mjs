// From site/, point to the Greenware output root and reviewed poster folder.
// Reuse versioned showcase files. Only stage explicitly indexed examples.
import { createHash } from 'node:crypto'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

const [bundles, posters] = process.argv.slice(2)
if (!bundles || !posters) throw Error('Provide the bundle root and poster folder')
const index = JSON.parse(readFileSync('../examples/index.json', 'utf8')).examples
const parents = { gallery:'tides', berth:'dock', pumpvault:'vault', aurora_pass:'summit', frostwater:'lagoon', ridge_lake:'ridge_lake' }
const approved = new Set(['tides','dock','vault','aurelian'])
const output = 'public/library'
mkdirSync(output, {recursive:true})
const entries = {}
function stage(path, ext) {
  const data = readFileSync(path)
  if (!data.length || data.length >= 25*1024*1024) throw Error('Unexpected size '+path)
  const name = createHash('sha256').update(data).digest('hex').slice(0,20)+ext
  writeFileSync(join(output,name),data)
  return '/library/'+name
}
for (const row of index) {
  const [folder, leaf] = row.entry.split('/')
  const name = leaf.split('.')[0]
  const scene = row.tags.includes('scene')
  const component = row.tags.includes('component')
  const key = scene || component ? parents[folder] : name
  // Use complete standalone assets for the uncompressed workshop scenes.
  // This preserves the wheels of the trolley and skinned children.
  const separate = component && !approved.has(key)
  const part = component && !separate ? name : ''
  const folderName = separate ? join(bundles,key,'assets',name) : join(bundles,key)
  const model = approved.has(key)
    ? '/models/'+JSON.parse(readFileSync('src/data/'+key+'.model.json','utf8')).file
    : stage(join(folderName,name+(scene?'.scene':'')+'.glb'),'.glb')
  const id = component ? key+'-'+name : key
  entries[row.id]={model,part,poster:stage(join(posters,id+'.jpg'),'.jpg')}
}
writeFileSync(join(output,'index.json'),JSON.stringify(entries,null,2)+'\n')
console.log('Staged',Object.keys(entries).length,'examples')


const {workshops} = JSON.parse(readFileSync('../examples/index.json','utf8'))
const sources = {}
for (const [folder, names] of Object.entries(workshops)) {
  for (const name of names.filter(n=>n.endsWith('.py'))) {
    if (!/^[\w-]+$/.test(folder) || !/^[\w.-]+\.py$/.test(name)) throw Error('Invalid program path')
    sources[folder+'/'+name]=readFileSync(join('../examples',folder,name),'utf8').replaceAll('\r\n','\n')
    // In the display copy only, make Python's matrix products legible as operators.
    if(folder==='pumpvault' && name==='workshop.py'){
      sources[folder+'/'+name]=sources[folder+'/'+name].replace(/(parent\.matrix|\b[prn])@(?=self\.matrix|self\.origin|np\.stack)/g,'$1 @ ')
    }
  }
}
writeFileSync(join(output,'sources.json'),JSON.stringify(sources))
