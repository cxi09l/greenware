import { treeCards } from './dove-trees.js'
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js'
import figure from './data/figure.model.json'
import washModel from './data/wash.model.json'
import runoffModel from './data/runoff.model.json'
import { touchControls } from './dove-touch.js'
import { pacer } from './dove-pace.js'
import { readBytes } from './transfer'
import { characterPasses } from './character-passes'
import { cockpitArms, cockpitView, facing, approachBike } from './dove-arms.js'
import { fresh, advance, revs, roadOrigin } from './dove-drive.js'
import { mirrors } from './dove-mirrors.js'
import { levelsReady, batches, simplifyShadow } from './dove-batches.js'
import { roadShadows } from './dove-pages.js'
import { finishBike } from './dove-bike.js'
import { measureRide } from './dove-stats.js'
import './dove.css'
import { modelBytes } from './model-bytes'
import * as T from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
const renderer=new T.WebGLRenderer({antialias:true,powerPreference:'high-performance'})
// Phones and tablets get thumb controls, lighter distant plants and as many pixels as they can keep up with.
const phone=matchMedia('(pointer: coarse)').matches
document.body.classList.toggle('touch',phone)
const pace=phone?pacer(devicePixelRatio):null
if(pace)renderer.setPixelRatio(pace.ratio)
renderer.setSize(innerWidth,innerHeight)
renderer.shadowMap.enabled=true;renderer.shadowMap.type=T.PCFShadowMap
renderer.toneMapping=T.ACESFilmicToneMapping
renderer.toneMappingExposure=1.08
document.body.appendChild(renderer.domElement)
const scene=new T.Scene(), camera=new T.PerspectiveCamera(43,innerWidth/innerHeight,.042,660)
const controls=new OrbitControls(camera,renderer.domElement)
const sun=new T.DirectionalLight(0xffd59d,3.55),sky=new T.HemisphereLight(0xc8ddff,0xffc597,1.28)
sun.castShadow=true
sun.shadow.mapSize.set(1024,1024)
Object.assign(sun.shadow.camera,{left:-3,right:3,top:3,bottom:-3,near:.5,far:140})
sun.shadow.normalBias=.006;sun.shadow.bias=-.000033;sun.shadow.radius=2
sun.shadow.camera.updateProjectionMatrix()
scene.add(sun,sky,sun.target)
scene.fog=new T.FogExp2(0xe8d9cd,.0091)
const background=new T.Group()
scene.add(background)
const dome=new T.Mesh(new T.SphereGeometry(500,96,64),new T.ShaderMaterial({
 side:T.BackSide,depthWrite:false,uniforms:{s:{value:new T.Vector3()}},
 vertexShader:'varying vec3 v;void main(){v=position; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
 fragmentShader:`varying vec3 v;uniform vec3 s;
 float hash(vec2 p){vec3 a=fract(p.xyx*.1031);a+=dot(a,a.yzx+33.33);return fract((a.x+a.y)*a.z);}
 float noise(vec2 p){vec2 i=floor(p),u=fract(p);u=u*u*(3.-2.*u);return mix(mix(hash(i),hash(i+vec2(1,0)),u.x),mix(hash(i+vec2(0,1)),hash(i+1.),u.x),u.y);}
 void main(){
 vec3 d=normalize(v);float y=max(d.y,0.);float a=max(dot(d,s),0.);
 vec3 base=mix(vec3(1.1,1.04,.97),vec3(.065,.26,.6),1.-exp(-5.6*y));
 vec2 p=d.xz/max(.04,y)*vec2(.8,2.1);
 float b=noise(p)*.55+noise(2.2*p)*.28+noise(4.8*p)*.12+noise(12.2*p)*.05;
 base+=vec3(.58,.54,.52)*smoothstep(.58,.84,b)*smoothstep(.02,.22,y);
 gl_FragColor=vec4(base+vec3(1.,.8,.51)*(pow(a,8.)*.48+pow(a,128.)*2.+pow(a,2800.)*28.),1.);
 #include <tonemapping_fragment>
 #include <colorspace_fragment>
 }`}))
background.add(dome)
// Separate host dressing. Distant, triangulated ridge profiles, kept outside the authored terrain.
let rng=149531
function random(){rng=rng*16807%2147483647;return rng/2147483647}
const table=Array.from({length:2048},random)
function n(x,z){
 const ix=Math.floor(x),iz=Math.floor(z),tx=x-ix,tz=z-iz,at=(a,b)=>table[(a*37+b*271)&2047]
 return T.MathUtils.lerp(T.MathUtils.lerp(at(ix,iz),at(ix+1,iz),tx),T.MathUtils.lerp(at(ix,iz+1),at(ix+1,iz+1),tx),tz)
}
const $=id=>document.getElementById(id)
const clamp=T.MathUtils.clamp
const anisotropy=renderer.capabilities.getMaxAnisotropy()
const spanAt=i=>((i%4)+4)%4===1
const ROAD=2.67
const TILE=40
let origin=0,follow=false,drive=fresh(),stridePhase=0,walkBlend=0,travel=0
const center=x=>Math.round(x/TILE)
const offset=x=>x-center(x)*TILE

// A single mapped post. The enamel and band share UVs, never coplanar boxes.
function markers(){
 const pixels=new Uint8Array(4*128)
 for(let i=0;i<128;i++){
   const c=i>100&&i<120?[250,111,14]:i>93&&i<123?[46,39,31]:[222,207,175]
   const patina=(1-.45*Math.exp(-.044*i))*(.93+.07*random())
   pixels.set([...c.map(v=>v*patina),255],4*i)
 }
 const map=new T.DataTexture(pixels,1,128)
 map.colorSpace=T.SRGBColorSpace
 map.magFilter=T.LinearFilter;map.minFilter=T.LinearMipmapLinearFilter
 map.generateMipmaps=true;map.needsUpdate=true
 const posts=new T.InstancedMesh(new T.BoxGeometry(.09,1.09,.115),new T.MeshStandardMaterial({map}),512)
 let j=0
 for(let i=-17;i<=17;i++){
   for(const t of [-17,-8,8,17]){
     if(spanAt(i)&&Math.abs(t)<15)continue
     for(const z of [-2.98,2.98])posts.setMatrixAt(j++,new T.Matrix4().makeTranslation(i*TILE+t,2.895,z))
   }
 }
 posts.count=j
 posts.receiveShadow=true
 posts.name="Markers"
 scene.add(posts)
 return posts
}

// Put grit, irregular streaks and chips on steel and concrete in physical coordinates.
function weather(m){
 m.onBeforeCompile=shader=>{
   shader.vertexShader='varying vec3 steel;\n'+shader.vertexShader.replace('#include <begin_vertex>','#include <begin_vertex>\nsteel=position;')
   shader.fragmentShader=`varying vec3 steel;
   float speck(vec3 p){p=fract(p*.1031);p+=dot(p,p.zyx+31.32);return fract((p.x+p.y)*p.z);}
   float stain(vec3 p){
     vec3 i=floor(p),s=fract(p);s=s*s*(3.-2.*s);
     vec3 e=vec3(1,0,0);
     return mix(mix(mix(speck(i),speck(i+e),s.x),mix(speck(i+e.yxz),speck(i+e+e.yxz),s.x),s.y),
     mix(mix(speck(i+e.zyx),speck(i+e+e.zyx),s.x),mix(speck(i+e.yzx+e.yxz),speck(i+1.),s.x),s.y),s.z);
   }
   `+shader.fragmentShader.replace('#include <color_fragment>',`#include <color_fragment>
     float faded=stain(steel*vec3(18.,1.25,21.))*.36+stain(steel*4.)*.40+stain(steel*68.)*.24;
     float grains=speck(floor(steel*317.));
     float fine=1.-smoothstep(.002,.01,length(fwidth(steel)));
     diffuseColor.rgb*=.48+.93*faded+.32*(grains-.5)*fine;
     diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.061,.038,.023),smoothstep(.643,.79,faded)*.72);
   `)
 }
}
function detailPavement(m){
 m.onBeforeCompile=shader=>{
   shader.fragmentShader=shader.fragmentShader.replace('#include <map_fragment>',`#include <map_fragment>
    vec2 grid=vMapUv*vec2(3400.,1948.);
    vec2 i=floor(grid);
    vec3 p=fract(i.xyx*.1031);p+=dot(p,p.yzx+33.33);
    float fleck=fract((p.x+p.y)*p.z)-.5;
    diffuseColor.rgb*=1.+fleck*.42*(1.-smoothstep(.3,2.5,length(fwidth(grid))));
   `)
 }
}
function dressBridge(bridge,road){
 bridge.traverse(o=>{
   if(!o.isMesh)return
   const mat=o.material
   if(mat.name==='asphalt'){
     const g=o.geometry,pos=g.attributes.position,uv=[]
     for(let i=0;i<pos.count;i++)uv.push(.5+pos.getX(i)/9.6,.5-pos.getZ(i)/5.5)
     g.setAttribute('uv',new T.Float32BufferAttribute(uv,2))
     g.deleteAttribute('tangent')
     o.material=road.clone()
     o.material.vertexColors=false
     detailPavement(o.material)
   }else if(mat.name==='stripe'||mat.name==='signal'){
     // The road texture already contains the worn striping. Keep hazard boards and rail reflectors.
     const g=o.geometry,src=g.index.array,filtered=[]
     for(let i=0;i<src.length;i+=3){
       if(g.attributes.position.getY(src[i])>.1)filtered.push(src[i],src[i+1],src[i+2])
     }
     g.setIndex(filtered)
   }else weather(mat)
 })
}
// Mirror along the end planes. Both sides of each join then share the exact sampled rock profile.
function corridor(source,bridge){
 const stations=new T.Group()

 let road
 source.traverse(o=>{
   if(!o.isMesh)return
   if(['bitumen','blacktop'].includes(o.material.name))detailPavement(o.material)
   if(o.material.name==='bitumen')road=o
 })
 // The bridge takes over the middle 28 metres. Keep the real shoulders and approaches.
 const end=road.geometry.attributes.position
 for(let i=0;i<end.count;i++){
   end.setX(i,clamp(end.getX(i),-20,20))
   if(end.getY(i)>ROAD-.036)end.setY(i,ROAD)
 }
 road.geometry.computeBoundingBox()
 road.geometry.computeBoundingSphere()
 const geo=road.geometry.clone(),p=geo.attributes.position
 for(let j=0;j<p.count;j++){
   const value=p.getX(j),f=clamp((Math.abs(value)-4.795)/(20-4.795),0,1)
   p.setX(j,Math.sign(value)*(14+6*f))
   geo.attributes.uv.setX(j,.5+p.getX(j)/9.6)
 }
 geo.computeBoundingSphere()
 const grit=source.getObjectByName('fans').children.find(o=>o.material?.name==='grit')
 const edges=[[],[]]
 const pts=grit.geometry.attributes.position
 for(let j=0;j<pts.count;j++){
   if(Math.abs(pts.getZ(j))>15.999) edges[Number(pts.getZ(j)>0)].push([pts.getX(j),pts.getY(j),pts.getZ(j)])
 }
 const coords=[],uv=[],rgb=[],tri=[]
 for(const edge of edges){
   const samples=[...new Map(edge.map(p=>[p[0],p])).values()].sort((a,b)=>a[0]-b[0])
   for(let row=0;row<=60;row++){
     const v=row/60
     for(let col=0;col<samples.length;col++){
       const [x,y,z]=samples[col],d=z+Math.sign(z)*v*v*266
       const blend=T.MathUtils.smoothstep(v,.03,.47)
       const elevation=1.2+(n(x/19,d/24)-.35)*12+2.1*n(x/5,d/4)+v*15
       const k=coords.length/3
       coords.push(x,T.MathUtils.lerp(y,elevation,blend)+Math.min(1,v*17)*.63*(n(x*1.6,d*1.2)-.45),d)
       uv.push(x/3.8,-d/3.8)
       const tone=.59+.29*n(x/6,d/5)
       rgb.push(tone,tone*.79,tone*.75)
       if(row&&col){
         const a=k-samples.length
         if(z>0)tri.push(a-1,k-1,k,a-1,k,a)
         else tri.push(a-1,k,k-1,a-1,a,k)
       }
     }
   }
 }
 const skirt=new T.BufferGeometry()
 for(const [key,array,d] of [['position',coords,3],['uv',uv,2],['color',rgb,3]])skirt.setAttribute(key,new T.Float32BufferAttribute(array,d))
 skirt.setIndex(tri);skirt.computeVertexNormals()
 const apron=new T.Mesh(skirt,grit.material)
 apron.receiveShadow=true
 for(let i=-17;i<=17;i++){
   const tile=source.clone()
   tile.position.x=i*TILE
   tile.scale.x=i%2?-1:1
   tile.add(apron.clone())
   if(spanAt(i)){
     tile.remove(tile.getObjectByName('span'))
     tile.traverse(o=>{if(o.isMesh&&o.material.name==='bitumen')o.geometry=geo})
     const arch=bridge.clone()
     arch.position.set(0,ROAD,0)
     tile.add(arch)
   }
   for(const node of tile.children){
     if(!/^(scrub|joshua)/.test(node.name))continue
     const phase=((i%4)+4)%4
     if(phase)node.rotateY(Math.sin(phase*5+node.position.x)*2)
   }
   stations.add(tile)
 }
 const cards=treeCards(renderer,stations)
 // Mirrors stop at 77 m. Distant silhouettes belong to the main view only.
 cards.layers.set(7)
 camera.layers.enable(7)
 const instances=batches(stations,phone)
 // Original terrain stays available for walking raycasts, outside the render list.
 stations.userData.tiles=stations.children.slice()
 stations.clear()
 stations.add(instances.group,cards)
 stations.userData.instances=instances
 stations.traverse(o=>{if(o.isMesh)pages.bind(o.material)})
 scene.remove(source)
 scene.add(stations)
 return stations
}
const pages=roadShadows(renderer)
const measure=measureRide(renderer,camera)
let posts,rearView,rider,walkFacing=0
const views=[[3.65,-15.48,2.38,-3.49,-5.35,2.97,46]]
let index=0
function render(){
 if(!land || !posts)return
 measure(()=>{
   const direction=dome.material.uniforms.s.value
   pages.bake(land,posts,direction)
   rearView(renderer,scene,land,camera,dome,sun)
   land.userData.instances.prepare(camera)
   if(mode==='walk')sun.target.position.set(foot.x-origin,foot.y-.98,foot.z)
   else sun.target.position.copy(bike.position)
   sun.position.copy(sun.target.position).addScaledVector(direction,60)
   dome.position.x=camera.position.x
   renderer.render(scene,camera)
 })
}
function angle(evening){
 sun.position.set(evening?-43:44,evening?26:47,evening?32:22)
 dome.material.uniforms.s.value.copy(sun.position).normalize()
 sun.color.set(evening?0xffcd90:0xffe3c2)
 sun.intensity=evening?3.8:3.05
 sky.intensity=evening?1.26:1.48
}
function pose(i,evening=true){
 const [x,y,z,a,b,c,fov]=views[i];index=i;angle(evening)
 camera.fov=camera.aspect<1?63:fov;
 if(camera.aspect<1){controls.target.set(-1.4,2.1,4.8);camera.position.set(1.45,2.6,15.35);camera.updateProjectionMatrix();controls.update();render();return}
 camera.position.set(x,z,-y);camera.updateProjectionMatrix()
 controls.target.set(a,c,-b);controls.update()
 render()
}

const keys=new Set()
let mode='view',wet=false,noon=false,x=-10,z=1.18,dir=1,speed=0,heading=0,pitch=0,bike,land
let glance=0,tilt=0,drag=0
let foot=new T.Vector3(),tip='',last=0,steer=0
const sites={}
const ray=new T.Raycaster(new T.Vector3(),new T.Vector3(0,-1,0))
// Four times less texture memory. The rider is a hand's width tall on a phone.
function halveTextures(root){
 const done=new Set()
 root.traverse(o=>{
   for(const m of [o.material].flat())for(const t of Object.values(m??{})){
     if(!t?.isTexture||done.has(t.source)||!(t.image?.width>1024))continue
     done.add(t.source)
     const small=document.createElement('canvas')
     small.width=t.image.width/2;small.height=t.image.height/2
     small.getContext('2d').drawImage(t.image,0,0,small.width,small.height)
     t.image.close?.()
     t.source.data=small
     t.source.needsUpdate=true
   }
 })
}
async function start(){
 await levelsReady
 const {media}=await (await fetch(__WORKSHOPS_URL__)).json()
 async function load(name){
   const packed={dove:washModel,runoff:runoffModel}[name]
   const data=packed ? await readBytes(packed,new AbortController().signal,n=>{
     if(!land)$('status').textContent='Opening the wash… '+Math.floor(100*n/packed.bytes)+'%'
   }) : await modelBytes(media['local:dove/'+name].model)
   const {scene:root}=await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).parseAsync(data,'')
   root.traverse(o=>{if(!o.isMesh)return
     // pack-wash.mjs already reduced these. Keep its surface.
     if(packed&&['quartz','grit'].includes(o.material.name))o.geometry.userData.reduced=true
     o.castShadow=o.receiveShadow=true
     for(const t of [o.material.map,o.material.normalMap])if(t){t.anisotropy=anisotropy;t.needsUpdate=true}})
   scene.add(root)
   return root
 }
 const [dry,bridge,motorcycle]=await Promise.all(['dove','trestle','kestrel'].map(load))
 let asphalt
 dry.traverse(o=>{if(o.material?.name==='bitumen')asphalt=o.material})
 dressBridge(bridge,asphalt)
 scene.remove(bridge)
 land=sites.dry=corridor(dry,bridge)
 bike=motorcycle
 rearView=mirrors(bike,phone)
 finishBike(bike)
 bike.traverse(o=>{if(o.isMesh)pages.bind(o.material)})
 let loading=false,arms
 async function loadGuest(){
   if(!__FIGURE__ || rider || loading)return
   loading=true
   const label=$('rider')
   label.textContent='Loading rider…'
   try{
     const [{createFigureRider},bytes]=await Promise.all([
       import('./dove-figure.js'),readBytes(figure,new AbortController().signal)
     ])
     const gltf=await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).parseAsync(bytes,'')
     const next=createFigureRider(gltf)
     if(phone)halveTextures(gltf.scene)
     gltf.scene.traverse(o=>{
       if(!o.isMesh)return
       o.frustumCulled=false
       o.castShadow=o.receiveShadow=true
       pages.bind(o.material)
       o.userData.rider=true
     })
     arms=cockpitArms(gltf.scene)
     const passes=characterPasses(gltf.scene)
     passes?.camera(camera)
     passes?.light(sun)
     if(passes){
       simplifyShadow(passes.shadow,phone?36000:90000)
       passes.shadow.userData.rider=true
     }
     rider=next
     label.textContent='Bane · Fan art'
   }catch(error){
     console.error(error)
     label.textContent='Retry rider'
   }finally{loading=false}
 }
 $('rider').onclick=loadGuest
 function showRider(){
   if(!rider)return
   const mounted=mode==='ride'
   rider.root.visible=mounted||(follow&&mode==='walk')
   arms(mounted&&!follow)
   if(!rider.root.visible)return
   const parent=mounted?bike:scene
   if(rider.root.parent!==parent)parent.add(rider.root)
   if(mounted){
     rider.root.position.set(0,0,0)
     rider.root.rotation.set(0,0,0)
     rider.poseRide({roll:drive.roll,speed,brake:drive.brake})
   }else{
     rider.root.position.set(foot.x-origin,foot.y-1.65,foot.z)
     rider.root.rotation.set(0,-walkFacing,0)
     rider.poseWalk({phase:stridePhase,blend:walkBlend})
   }
 }
 const wheels=['roll_front','roll_rear'].map(k=>bike.getObjectByName(k))
 const rest=wheels.map(o=>o?.quaternion.clone())
 const hubs=wheels.map(o=>o.position.clone())
 const lift=-new T.Box3().setFromObject(bike).min.y
 const dial=document.createElement('canvas')
 dial.width=dial.height=256
 const ink=dial.getContext('2d')
 const gaugeTexture=new T.CanvasTexture(dial)
 gaugeTexture.colorSpace=T.SRGBColorSpace
 const gauge=new T.Mesh(new T.CircleGeometry(.051,48),new T.MeshBasicMaterial({map:gaugeTexture}))
 gauge.name="Speedometer"
 gauge.position.set(.346,1.061,0)
 gauge.lookAt(-.03,1.95,0)
 bike.add(gauge)
 let prev=-1
 function indicate(kmh){
   if(kmh===prev)return
   prev=kmh
   ink.fillStyle='#132024';ink.fillRect(0,0,256,256)
   ink.save()
   ink.translate(128,128)
   ink.textAlign='center'
   for(let j=0;j<=48;j++){
     ink.save();ink.rotate((j/48-.5)*4.6)
     ink.fillStyle=j>38?'#fa4d26':'#ffe0a2'
     ink.fillRect(-2,-119,4,j%4?7:17)
     ink.restore()
   }
   ink.fillStyle='#f6d494';ink.font='bold 21px monospace';ink.fillText('KESTREL',0,-48)
   ink.font='bold 64px monospace';ink.fillText(String(kmh),0,22)
   ink.font='20px monospace';ink.fillText('km/h',0,58)
   ink.rotate((kmh/100-.5)*4.6);ink.fillStyle='#ff6020';ink.fillRect(-4,-118,8,30)
   ink.restore()
   gaugeTexture.needsUpdate=true
 }
 let spin=0
 function park(dt=0){
   indicate(Math.round(speed*3.6))
   // One coplanar running surface across both bridge types and all approaches.
   bike.position.set(x-origin,ROAD+lift+.002,z)
   bike.rotation.set(drive.roll,(dir===1?0:Math.PI)-drive.yaw,drive.dive,'YXZ')
   wheels.forEach((w,i)=>{
     w.position.copy(hubs[i])
     w.position.y-=hubs[i].x*Math.sin(drive.dive)
     w.quaternion.copy(rest[i]).multiply(new T.Quaternion().setFromAxisAngle(new T.Vector3(0,0,-1),spin))
   })
 }
 posts=markers()
 pages.bind(posts.material)
 dome.name='Sky'
 $('cost').ontoggle=render
 park()
 function ui(message){if(message!==tip){tip=message;$('status').textContent=message}}
 const walkTip=phone?'Left thumb to walk · Drag to look':'WASD to walk · Click to look · E to ride nearby'
 const touch=touchControls({act:()=>change(mode==='ride'?'walk':'ride'),camera:viewToggle})
 let transition=null,stopping=false
 function change(next){
   if(transition && (next==='ride'||next==='walk'))return
   if(next==='walk' && mode==='ride' && speed>.05){
     stopping=true
     keys.clear()
     return
   }
   stopping=false
   if(next===mode&&!controls.enabled)return
   transition=null
   if(next==='ride'&&mode==='walk'&&Math.hypot(foot.x-x,foot.z-z)>2.8){
     ui(phone?'Walk closer to the bike to ride.':'Walk closer or select Bike to return.')
     return
   }
   if(__FIGURE__ && ((next==='ride'&&mode!=='ride')||(next==='walk'&&mode==='ride'))){
     const fromFoot=mode==='walk'
     const approach=fromFoot?(foot.z-z)*dir:-z*dir
     let side=approach>0?1:-1
     if(spanAt(center(x))&&Math.abs(offset(x))<15.2&&Math.abs(z+dir*side*.55)>2.33){
       if(Math.abs(foot.x-x)<1.04){ui('Mount from the road side');return}
       side=-side
     }
     const start=fromFoot?new T.Vector3((foot.x-x)*dir,foot.y-1.65-bike.position.y,approach):new T.Vector3(-.37,0,side*.55)
     transition={side,mount:next==='ride',seconds:0,...approachBike(start,side)}
   }
   keys.clear()
   drive=fresh()
   origin=roadOrigin(x)
   speed=steer=0
   park()
   if(next!==mode){glance=tilt=0}
   mode=next
   if(rider)rider.root.visible=false
   if(mode==='ride'||mode==='walk')loadGuest()
   const orbit=next==='view'||next==='park'
   if(orbit&&document.pointerLockElement===renderer.domElement)document.exitPointerLock()
   controls.enabled=orbit
   document.querySelector('section').hidden=orbit
   for(const id of ['view','park','ride','walk']) $(id).setAttribute('aria-pressed',String(id===next))
   $('turn').hidden=orbit
   $('camera').hidden=orbit
   $('rider').hidden=orbit||!__FIGURE__
   touch.show(next)
   angle(!noon)
   if(next==='view'){pose(0,!noon);ui('Drag to orbit · Choose Bike to inspect the Kestrel 450')}
   if(next==='park'){
     camera.position.set(x-origin+1.99*dir,3.59,z+2.56*dir)
     camera.fov=Math.min(104,36/Math.min(1,camera.aspect*.93))
     controls.target.set(x-origin,3.31,z)
     controls.update()
     ui('Kestrel 450 · Drag to orbit · Scroll to zoom')
   }
   if(next==='walk'){
     foot.set(x-1.05*dir,4.34,z+(z>0?-1:1))
     heading=dir===1?0:Math.PI
     walkFacing=heading
     pitch=-.18
     ui(walkTip)
   }
   if(!orbit) camera.fov=follow?58:next==='ride'?cockpitView.fov:65
   camera.updateProjectionMatrix()
   render()
 }
 function stageMount(dt){
   const m=transition
   if(!rider){
     if(loading){ui('Preparing rider…');return true}
     transition=null
     return false
   }
   m.seconds+=dt
   if(rider.root.parent!==bike)bike.add(rider.root)
   rider.root.visible=true
   arms(false)
   const root=rider.root
   const time=m.seconds-m.walk
   if(time<0){
     const progress=m.seconds/m.walk
     m.step(root,progress)
     rider.poseWalk({phase:progress*m.length*2*Math.PI/1.21,blend:T.MathUtils.smoothstep(progress,0,.18)*(1-T.MathUtils.smoothstep(progress,.74,1))})
   }else{
     const t=clamp(time/1.95,0,1)
     root.position.set(0,0,0)
     root.rotation.set(0,0,0)
     rider.poseMount({t:m.mount?t:1-t,side:m.side})
     if(t>=1){
       if(!m.mount){
         foot.set(x+dir*m.stop.x,bike.position.y+1.65,z+dir*m.stop.z)
         walkBlend=stridePhase=0
         heading=walkFacing=dir===1?0:Math.PI
         ui(walkTip)
       }
       transition=null
       camera.fov=follow?58:m.mount?cockpitView.fov:65
       camera.updateProjectionMatrix()
       return false
     }
   }
   // One unobstructed shot from the mounting side. Keep the camera outside
   // the shoulder and the fuel tank until first-person visibility switches.
   const distance=3.15/Math.min(1,camera.aspect*1.18)
   const track=time<0 ? .5*(1-T.MathUtils.smoothstep(m.seconds/m.walk,.64,1)):0
   const cx=bike.position.x+track*root.position.x*dir,cz=z+track*root.position.z*dir
   camera.fov=45
   camera.updateProjectionMatrix()
   camera.position.set(cx+dir*distance*.53,bike.position.y+1.45,cz+dir*m.side*distance*.86)
   camera.lookAt(cx-.19*dir,bike.position.y+.96,cz)
   ui(m.mount?'Mounting…':'Dismounting…')
   return true
 }
 function turn(){
   if(transition||stopping)return
   if(mode==='walk') heading+=Math.PI
   if(mode==='ride'){dir*=-1;drive=fresh();speed=steer=0;park()}
 }
 for(const k of ['ride','walk','view','park'])$(k).onclick=()=>change(k)
 function viewToggle(){
   if(controls.enabled)return
   follow=!follow
   $('rider').hidden=!__FIGURE__
   if(follow)loadGuest()
   $('camera').textContent=(follow?'First person':'Follow')+(phone?'':' · C')
   camera.fov=follow?58:mode==='ride'?cockpitView.fov:65
   camera.updateProjectionMatrix()
 }
 $('camera').onclick=viewToggle
 $('turn').onclick=turn
 $('day').onclick=()=>{
   noon=!noon
   $('day').setAttribute('aria-pressed',String(noon))
   angle(!noon);render()
 }
 $('rain').onclick=async()=>{
   $('rain').disabled=true
   try{
     if(!sites.runoff){$('rain').textContent='Loading…';sites.runoff=corridor(await load('runoff'),bridge)}
     wet=!wet
     land.visible=false
     land=wet?sites.runoff:sites.dry
     land.visible=true
     $('rain').setAttribute('aria-pressed',String(wet))
     render()
   }catch(err){console.error(err);ui('Could not load the runoff. Try again.')}
   finally{$('rain').disabled=false;$('rain').textContent='Runoff'}
 }
 const canvas=renderer.domElement
 const locked=()=>document.pointerLockElement===canvas
 let finger=null
 function lookBy(dx,dy){
   if(mode==='walk'){
     heading+=dx*.003
     pitch=clamp(pitch-.003*dy,-1.3,1.3)
   }else if(mode==='ride'){
     glance=clamp(glance+dx*.003,-Math.PI,Math.PI)
     tilt=clamp(tilt-dy*.003,-1,1.35)
   }
 }
 canvas.onpointerdown=e=>{
   if(!controls.enabled&&!locked()){
     drag=0
     finger=[e.pointerId,e.clientX,e.clientY]
     canvas.setPointerCapture(e.pointerId)
   }
 }
 canvas.onpointermove=e=>{
   if(!locked()&&finger?.[0]===e.pointerId&&canvas.hasPointerCapture(e.pointerId)&&!controls.enabled){
     // Safari on iPhone reports no movementX for a finger.
     const dx=e.clientX-finger[1],dy=e.clientY-finger[2],gain=e.pointerType==='touch'?1.9:1
     finger=[e.pointerId,e.clientX,e.clientY]
     drag+=Math.abs(dx)+Math.abs(dy)
     lookBy(dx*gain,dy*gain)
   }
 }
 canvas.onpointerup=canvas.onpointercancel=e=>{if(finger?.[0]===e.pointerId)finger=null}
 canvas.onclick=e=>{
   if(controls.enabled || locked() || drag>4 || e.pointerType==='touch')return
   try{canvas.requestPointerLock?.()?.catch(()=>{})}catch{/* Drag remains available. */}
 }
 document.addEventListener('mousemove',e=>{if(locked())lookBy(e.movementX,e.movementY)})
 document.addEventListener('pointerlockchange',()=>{
   if(!locked()){glance=tilt=0;keys.clear()}
   if(mode==='walk')ui(locked()?'WASD walk · Esc release · E ride':'WASD walk · Click or drag to look · E ride')
 })
 for(const b of document.querySelectorAll('[data-key]')){
   b.onpointerdown=e=>{b.setPointerCapture(e.pointerId);keys.add(b.dataset.key)}
   b.onlostpointercapture=()=>keys.delete(b.dataset.key)
 }
 addEventListener('keydown',e=>{
   const k=e.key.toLowerCase()
   keys.add(k)
   if(!e.repeat&&k==='e')change(mode==='ride'?'walk':'ride')
   if(!e.repeat&&k==='r')turn()
   if(!e.repeat&&k==='c')viewToggle()
   if(!e.repeat&&k==='f'){glance=tilt=0}
 })
 addEventListener('keyup',e=>keys.delete(e.key.toLowerCase()))
 addEventListener('blur',()=>{keys.clear();touch.release();speed=0})
 const axis=(a,b)=>Number(keys.has(a))-Number(keys.has(b))
 const look=new T.Vector3()
 function frame(time){
   requestAnimationFrame(frame)
   const dt=Math.min(.1,Math.max(0,(time-last)/1000))
   if(pace&&!controls.enabled&&pace.frame(time-last))renderer.setPixelRatio(pace.ratio)
   last=time
   if(controls.enabled)return
   if(phone)touch.offer(transition||stopping?'':mode==='ride'?'Get off':Math.hypot(foot.x-x,foot.z-z)<=2.8?'Ride':'')
   if(transition&&stageMount(dt)){render();return}
   const hand=touch.state, push=mode==='ride'?(hand.brake?-1:hand.gas):hand.y
   const f=stopping?-1:clamp(axis('w','s')+push,-1,1),r=stopping?0:clamp(axis('d','a')+hand.x,-1,1)
   // Let go in the saddle and the view returns to the road.
   if(phone&&mode==='ride'&&!finger){glance=T.MathUtils.damp(glance,0,3.5,dt);tilt=T.MathUtils.damp(tilt,0,3.5,dt)}
   if(mode==='ride'){
     const step=advance(drive,dt,f,r,z*dir)
     x+=dir*step.dx
     origin=roadOrigin(x)
     z=dir*step.z
     speed=drive.speed
     travel+=step.distance
     spin=(spin+step.distance/.315)%(2*Math.PI)
     park(dt)
     if(stopping && speed<=.05){change('walk');return}
     const u=dir*Math.cos(drive.yaw),v=dir*Math.sin(drive.yaw)
     const bx=x-origin
     if(follow){
       const back=4.15
       const a=drive.yaw+glance, elevation=clamp(.235-tilt,-.075,1.2)
       camera.position.set(bx-dir*Math.cos(a)*back*Math.cos(elevation),bike.position.y+1.12+back*Math.sin(elevation),z-dir*Math.sin(a)*back*Math.cos(elevation))
       camera.lookAt(bx+u*.68,bike.position.y+1.12,z+v*.68)
     }else{
       const {back,height,down}=cockpitView
       const sway=Math.sin(drive.roll)*1.18
       camera.position.set(bx-u*back-v*sway,bike.position.y+height,z-v*back+u*sway)
       const a=drive.yaw+glance, elevation=tilt-down
       camera.lookAt(look.set(dir*Math.cos(a),Math.tan(elevation),dir*Math.sin(a)).add(camera.position))
     }
     camera.rotateZ(-drive.roll*(follow ? .085 : .33))
     ui(stopping?'Braking to dismount…':phone?Math.round(speed*3.6)+' km/h · Gear '+(drive.gear+1)+' · '+(travel/1000).toFixed(2)+' km':Math.round(speed*3.6)+' km/h · Gear '+(drive.gear+1)+' · '+Math.round(revs(speed,drive.gear)/100)*100+' rpm · '+(travel/1000).toFixed(2)+' km · '+(locked()?'F centre · Esc release':'Click to look')+' · E dismount')
   }else{
     const stride=dt*1.74/Math.max(1,Math.hypot(f,r))
     const u=Math.cos(heading),v=Math.sin(heading)
     let nx=foot.x+stride*(u*f-v*r)
     const edge=spanAt(center(nx))&&Math.abs(offset(nx))<14.8?2.33:14
     if(Math.abs(foot.z)>edge)nx=foot.x
     const nz=clamp(foot.z+stride*(v*f+u*r),-Math.max(edge,Math.abs(foot.z)),Math.max(edge,Math.abs(foot.z)))
     const oldX=foot.x,oldZ=foot.z
     if((f||r)&&!(Math.abs(nx-x)<1.04&&Math.abs(nz-z)<.5)){
       let y=2.69
       if(Math.abs(nz)>2.70){
         ray.ray.origin.set(nx-origin,foot.y-1.1,nz)
         ray.far=1.26
         const hit=ray.intersectObject(land.userData.tiles[center(nx-origin)+17].getObjectByName("fans"),true)[0]
         y=hit?hit.point.y:NaN
       }
       if(Math.abs(y+1.65-foot.y)<.56) foot.set(nx,y+1.65,nz)
     }
     const moved=Math.hypot(foot.x-oldX,foot.z-oldZ)
     walkFacing=facing(walkFacing,foot.x-oldX,foot.z-oldZ,dt)
     stridePhase+=moved*2*Math.PI/1.21
     walkBlend=T.MathUtils.damp(walkBlend,moved>0?1:0,10,dt)
     origin=roadOrigin(foot.x)
     bike.position.x=x-origin
     const fx=foot.x-origin
     const bob=walkBlend*Math.sin(2*stridePhase)*.026
     const sway=walkBlend*Math.sin(stridePhase)*.033
     if(follow){
       const distance=3.4*Math.cos(pitch)
       camera.position.set(fx-u*distance,foot.y+.3-2.5*Math.sin(pitch),foot.z-v*distance)
       camera.lookAt(fx+u*.5,foot.y-.49,foot.z+v*.5)
     }else{
       camera.position.set(fx-v*sway,foot.y+bob,foot.z+u*sway)
       camera.lookAt(look.set(u,Math.tan(pitch),v).add(camera.position))
       camera.rotateZ(-sway*.27)
     }
   }
   showRider()
   render()
 }
 if(phone)$('camera').textContent='Follow'
 change('view')
 document.querySelector('nav').hidden=false
 controls.addEventListener('change',render)
 addEventListener('resize',()=>{renderer.setSize(innerWidth,innerHeight);camera.aspect=innerWidth/innerHeight;camera.updateProjectionMatrix();if(controls.enabled)change(mode);else render()})
 requestAnimationFrame(frame)
}
start().catch(e=>{console.error(e);$('status').textContent='Could not load Dove Wash. Reload to retry.'})
