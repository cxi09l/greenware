import './base.css'
import './examples.css'
import catalog from '../../examples/index.json'
import { pick, safe } from './ui'
import type { ModelView } from './example-model'

type Entry = typeof catalog.examples[number]
declare const __FIGURE__: boolean, __STUDIES__: boolean, __WORKSHOPS_URL__: string
type Media = Record<string,{model:string|string[], poster:string, part:string}>
const rows = [...catalog.examples]
const studies:Record<string,string>={}
const showcases:Record<string,string>={'example:gallery/tides':'tides','example:berth':'aurelian','local:dove/dove':'dove'}
if (__FIGURE__) showcases['example:pumpvault']='bane'
const featured=['example:gallery/tides','example:berth',...(__FIGURE__?['example:pumpvault']:[]),'local:dove/dove',
  'example:aurelian','local:dove/joshua','example:gallery/armillary','local:dove/kestrel','example:gallery/griffin','local:dove/culvert','example:gallery/lion','local:dove/scrub','local:slipway/dinghy','example:surveyor','example:pipit']
const rank=(r:Entry)=>featured.includes(r.id)?featured.indexOf(r.id):featured.length
const play=(key:string)=>key==='dove'?'/dove/':'/#view/'+key+'/play'
const subject:Record<string,string>={tides:'Solar clock',...(__FIGURE__?{bane:'Bane · Fan art'}:{}),aurelian:'Aurelian',dove:'Ride or walk'}
let sources:Promise<Record<string,string>>|undefined
const input = pick<HTMLInputElement>('input')
const filter = pick<HTMLSelectElement>('nav select')
const cards = pick('#cards')
const file = pick<HTMLSelectElement>('#file')
const title = (s:string) => s.replaceAll('_',' ').replace(/\b[a-z]/g,c=>c.toUpperCase())
const workshop = (row:Entry) => row.entry.split('/')[0]
const folderNames = [...new Set(rows.map(workshop))].sort()
const href = (r:Entry) => '#item/'+encodeURIComponent(r.id)
let media:Media, current:Entry | undefined, view:ModelView | undefined
let mode = 'scene', request:AbortController | undefined, readNumber=0

function browse() {
  const query = input.value.toLowerCase().trim().split(/\s+/)
  const results = rows.filter(r=>r.tags.includes(mode) && (!filter.value || workshop(r)===filter.value) &&
    query.every(q=>[r.title, subject[showcases[r.id]]||"", r.entry, ...r.tags,r.description].join(' ').toLowerCase().includes(q)))
  for (const button of document.querySelectorAll<HTMLButtonElement>('[data-mode]')) {
    button.setAttribute('aria-pressed',String(button.dataset.mode===mode))
    pick('span',button).textContent=String(rows.filter(r=>r.tags.includes(button.dataset.mode!)).length)
  }
  pick('#status').textContent=results.length ? results.length+' '+(results.length===1?'result':'results') : 'No matches. Try another workshop or search.'
  cards.classList.toggle('assets',mode==='asset')
  cards.innerHTML=results.map(r=>{
    const key=showcases[r.id]
    const poster=key && key!=='dove'?'/stills/'+key+'-800.webp':media[r.id].poster
    return `<article><a href="${key?play(key):href(r)}">
      <img src="${safe(poster)}" loading="lazy" alt="">
      <span>${key?subject[key]:safe(title(workshop(r)))}</span><strong>${safe(r.title)}</strong></a>
      ${key?`<div><a href="${play(key)}">Open scene ↗</a><a href="${href(r)}">Inspect setting &amp; code</a></div>`:''}</article>`
  }).join('')
}

async function source() {
  const n=++readNumber, path=file.value
  pick('#github').hidden=path in studies
  pick<HTMLAnchorElement>('#github').href='https://github.com/instruktlabs/greenware/blob/main/examples/'+path
  const code=pick('code')
  code.textContent='Loading…'
  try {
    sources??=fetch('/library/sources.json').then(r=>r.json())
    const body=studies[path]??(await sources)[path]
    if(!body)throw Error('Missing program')
    if (n===readNumber) code.textContent=body
  } catch {if(n===readNumber) code.textContent='Could not load this file. Try the repository link.'}
}

async function route() {
  request?.abort()
  view?.dispose()
  view=undefined
  const row=rows.find(r=>href(r)===location.hash)
  pick('#detail').hidden=!row
  pick('#browse').hidden=!!row
  if (!row) {
    mode=location.hash==='#assets'?'asset':'scene'
    document.title='Examples · Greenware'
    browse()
    if (current) document.querySelector<HTMLAnchorElement>('a[href="'+href(current)+'"]')?.focus()
    current=undefined
    return
  }
  current=row
  request=new AbortController()
  const signal=request.signal
  window.scrollTo({top:0,behavior:'instant'})
  document.title=row.title+' · Greenware'
  pick('#title').textContent=row.title
  pick('#description').textContent=row.description
  pick('#edit').textContent=row.edit
  pick<HTMLAnchorElement>('#back').href=mode==='asset'?'#assets':'#scenes'
  pick('#related').innerHTML=rows.filter(r=>r!==row&&workshop(r)===workshop(row))
    .map(r=>`<a href="${href(r)}">${safe(r.title)}</a>`).join('')||'Single asset'
  const full=pick<HTMLAnchorElement>('#complete'), key=showcases[row.id]
  full.hidden=!key
  if(key){
    full.href=play(key)
    full.textContent='Open full scene · '+subject[key]+' ↗'
    pick('#description').append(' This inspector counts the workshop setting alone.')
  }
  const folder=workshop(row)
  file.replaceChildren(...[row.entry,...Object.values(catalog.workshops[folder as keyof typeof catalog.workshops]??Object.keys(studies).filter(p=>p.startsWith(folder+'/')).map(p=>p.slice(folder.length+1)))
    .filter(s=>(s.endsWith('.py')||s.endsWith('.json')&&folder+'/'+s in studies)).map(s=>folder+'/'+s).filter(s=>s!==row.entry)].map(f=>new Option(f,f)))
  void source()
  for (const k of ['draws','triangles','count']) pick('#'+k).textContent='—'
  pick('#mode').textContent=''
  pick('#materials').replaceChildren()
  pick('#wire').setAttribute('aria-pressed','false')
  pick('#loading').textContent='Loading model…'
  try {
    const {openModel}=await import('./example-model')
    signal.throwIfAborted()
    const instance=await openModel(media[row.id],row.entry,signal)
    if (signal.aborted) {instance.dispose();return}
    view=instance
    pick('#loading').textContent=''
  } catch (err) {
    if (!signal.aborted) {
      console.error(err)
      pick('#loading').textContent='Could not open this 3D model. The source remains available below.'
    }
  }
}
pick('#jump').onclick=e=>{e.preventDefault();pick('#source').scrollIntoView();file.focus({preventScroll:true})}
pick('#wire').onclick=()=>view?.toggle()
pick('#reset').onclick=()=>view?.reset()
pick('#fit').onclick=()=>view?.fit()
file.onchange=source
input.oninput=browse
filter.onchange=browse
for (const folder of folderNames) filter.add(new Option(title(folder),folder))
for (const button of document.querySelectorAll<HTMLButtonElement>('[data-mode]'))
  button.onclick=()=>{ location.hash=button.dataset.mode==='asset'?'assets':'scenes' }
async function start(){
  const response=await fetch('/library/index.json')
  if(!response.ok) throw Error('Missing staged library')
  media=await response.json()
  if(__STUDIES__){
    const extra=await (await fetch(__WORKSHOPS_URL__)).json()
    rows.push(...extra.entries)
    Object.assign(studies,extra.files)
    Object.assign(media,extra.media)
    for(const folder of new Set(rows.map(workshop))) if(!folderNames.includes(folder)) filter.add(new Option(title(folder),folder))
  }
  rows.sort((a,b)=>rank(a)-rank(b))
  if (!rows.every(row=>media[row.id]?.poster && media[row.id]?.model)) throw Error('Incomplete library')
  addEventListener('hashchange',route)
  await route()
}
start().catch(e=>{console.error(e);pick('#status').textContent='Example media unavailable. Please reload the page.'})
