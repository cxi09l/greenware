import './dove.css'
import { modelBytes } from './model-bytes'
import * as T from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
const renderer=new T.WebGLRenderer({antialias:true,powerPreference:'high-performance'})
renderer.setSize(innerWidth,innerHeight)
renderer.shadowMap.enabled=true;renderer.shadowMap.type=T.PCFShadowMap
renderer.toneMapping=T.ACESFilmicToneMapping
renderer.toneMappingExposure=1.08
document.body.appendChild(renderer.domElement)
const scene=new T.Scene(), camera=new T.PerspectiveCamera(43,innerWidth/innerHeight,.042,660)
const controls=new OrbitControls(camera,renderer.domElement)
const sun=new T.DirectionalLight(0xffd59d,3.55),sky=new T.HemisphereLight(0xc8ddff,0xffc597,1.28)
sun.castShadow=true
sun.shadow.mapSize.set(4096,4096)
Object.assign(sun.shadow.camera,{left:-23,right:23,top:21,bottom:-21,near:.5,far:140})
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
const LIMIT=480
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
 posts.castShadow=posts.receiveShadow=true
 scene.add(posts)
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
 const extensions=[]
 let road
 source.traverse(o=>{
   if(!o.isMesh)return
   if(['bitumen','blacktop'].includes(o.material.name))detailPavement(o.material)
   if(o.material.name==='bitumen')road=o
 })
 // The bridge takes over the middle 28 metres. Keep the real shoulders and approaches.
 const end=road.geometry.attributes.position
 for(let i=0;i<end.count;i++)end.setX(i,clamp(end.getX(i),-20,20))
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
     if(i)node.rotateY(Math.sin(i*5+node.position.x)*2)
     extensions.push([i,node,node.name.startsWith('scrub')])
   }
   stations.add(tile)
 }
 stations.userData.dress=extensions
 scene.remove(source)
 scene.add(stations)
 return stations
}
function rangeDetail(road,x){
 for(const tile of road.children)tile.visible=Math.abs(x-tile.position.x)<206
 for(const [i,node,small] of road.userData.dress){
   const distance=Math.abs(x-i*TILE)
   node.visible=distance<(small?65:150)
   for(const mesh of node.children)mesh.castShadow=distance<43
 }
}
const views=[[3.65,-15.48,2.38,-3.49,-5.35,2.97,46]]
let index=0
function render(){
 if(land)rangeDetail(land,camera.position.x)
 dome.position.x=camera.position.x
 renderer.render(scene,camera)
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
let foot=new T.Vector3(),tip='',last=0,steer=0
const sites={}
const ray=new T.Raycaster(new T.Vector3(),new T.Vector3(0,-1,0))
async function start(){
 const {media}=await (await fetch('/library/studies.json')).json()
 async function load(name){
   const m=media[name==='runoff'?name:'local:dove/'+name]
   const {scene:root}=await new GLTFLoader().parseAsync(await modelBytes(m.model),'')
   root.traverse(o=>{if(!o.isMesh)return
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
 const wheels=['roll_front','roll_rear'].map(k=>bike.getObjectByName(k))
 const rest=wheels.map(o=>o?.quaternion.clone())
 const lift=-new T.Box3().setFromObject(bike).min.y
 const dial=document.createElement('canvas')
 dial.width=dial.height=256
 const ink=dial.getContext('2d')
 const gaugeTexture=new T.CanvasTexture(dial)
 gaugeTexture.colorSpace=T.SRGBColorSpace
 const gauge=new T.Mesh(new T.CircleGeometry(.051,48),new T.MeshBasicMaterial({map:gaugeTexture}))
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
 function park(){
   indicate(Math.round(speed*3.6))
   const crown=clamp((Math.abs(offset(x))-(spanAt(center(x))?14:4.8))/1.5,0,1)*clamp((20-Math.abs(offset(x)))/1.5,0,1)*.034*(1-Math.abs(z)/2.75)
   bike.position.set(x,2.674+lift+crown,z)
   bike.rotation.set(steer*.10,dir===1?0:Math.PI,0,'YXZ')
   wheels.forEach((w,i)=>{if(w)w.quaternion.copy(rest[i]).multiply(new T.Quaternion().setFromAxisAngle(new T.Vector3(0,0,-1),spin))})
 }
 markers()
 park()
 function ui(message){if(message!==tip){tip=message;$('status').textContent=message}}
 function change(next){
   if(next==='ride'&&mode==='walk'&&Math.hypot(foot.x-x,foot.z-z)>2.8){
     ui('Walk closer or select Bike to return.')
     return
   }
   keys.clear()
   speed=steer=0
   park()
   mode=next
   const orbit=next==='view'||next==='park'
   controls.enabled=orbit
   document.querySelector('section').hidden=orbit
   for(const id of ['view','park','ride','walk']) $(id).setAttribute('aria-pressed',String(id===next))
   $('turn').hidden=orbit
   sun.target.position.set(next==='view'?0:x,0,0)
   angle(!noon)
   sun.position.x+=sun.target.position.x
   if(next==='view'){pose(0,!noon);ui('Drag to orbit · Choose Bike to inspect the Kestrel 450')}
   if(next==='park'){
     camera.position.set(x+1.99*dir,3.59,z+2.56*dir)
     camera.fov=Math.min(104,36/Math.min(1,camera.aspect*.93))
     controls.target.set(x,3.31,z)
     controls.update()
     ui('Kestrel 450 · Drag to orbit · Scroll to zoom')
   }
   if(next==='walk'){
     foot.set(x-1.05*dir,4.34,z+(z>0?-1:1))
     heading=dir===1?0:Math.PI
     pitch=-.18
     ui('WASD to walk · Drag to look · E to ride nearby')
   }
   if(!orbit) camera.fov=next==='ride'?78:65
   camera.updateProjectionMatrix()
   render()
 }
 function turn(){
   if(mode==='walk') heading+=Math.PI
   if(mode==='ride'){dir*=-1;speed=steer=0;park()}
 }
 for(const k of ['ride','walk','view','park'])$(k).onclick=()=>change(k)
 $('turn').onclick=turn
 $('day').onclick=()=>{
   noon=!noon
   $('day').setAttribute('aria-pressed',String(noon))
   angle(!noon);sun.position.x+=sun.target.position.x;render()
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
 canvas.onpointerdown=e=>{if(mode==='walk') canvas.setPointerCapture(e.pointerId)}
 canvas.onpointermove=e=>{
   if(mode==='walk'&&canvas.hasPointerCapture(e.pointerId)){
     heading+=.004*e.movementX
     pitch=clamp(pitch-.004*e.movementY,-1.3,1.3)
   }
 }
 for(const b of document.querySelectorAll('[data-key]')){
   b.onpointerdown=e=>{b.setPointerCapture(e.pointerId);keys.add(b.dataset.key)}
   b.onlostpointercapture=()=>keys.delete(b.dataset.key)
 }
 addEventListener('keydown',e=>{
   const k=e.key.toLowerCase()
   keys.add(k)
   if(!e.repeat&&k==='e')change(mode==='ride'?'walk':'ride')
   if(!e.repeat&&k==='r')turn()
 })
 addEventListener('keyup',e=>keys.delete(e.key.toLowerCase()))
 addEventListener('blur',()=>{keys.clear();speed=0})
 const axis=(a,b)=>Number(keys.has(a))-Number(keys.has(b))
 const look=new T.Vector3()
 function frame(time){
   requestAnimationFrame(frame)
   const dt=Math.min(.08,(time-last)/1000)
   last=time
   if(controls.enabled)return
   const f=axis('w','s'),r=axis('d','a')
   if(mode==='ride'){
     speed=clamp(speed+dt*(f>0?6:f<0?-11:-2.2),0,21)
     const dx=dir*speed*dt
     x=clamp(x+dx,-LIMIT,LIMIT)
     steer=T.MathUtils.damp(steer,r*Math.min(1,speed/3),7,dt)
     z=clamp(z+dir*steer*dt*Math.min(3,speed*.61),-2.07,2.07)
     if(Math.abs(x)>=LIMIT)speed=0
     spin+=Math.abs(dx)/.315
     park()
     camera.position.set(x-.24*dir,bike.position.y+1.425,z)
     camera.lookAt(x+dir*5,2.79,z+dir*steer*.35)
     ui(Math.abs(x)>=LIMIT?'Road ends here · R to turn around':Math.round(speed*3.6)+' km/h · W accelerate · S brake · A/D steer · E dismount')
   }else{
     const stride=dt*3.4/Math.max(1,Math.hypot(f,r))
     const u=Math.cos(heading),v=Math.sin(heading)
     let nx=clamp(foot.x+stride*(u*f-v*r),-LIMIT-1,LIMIT+1)
     const edge=spanAt(center(nx))&&Math.abs(offset(nx))<14.8?2.33:14
     if(Math.abs(foot.z)>edge)nx=foot.x
     const nz=clamp(foot.z+stride*(v*f+u*r),-Math.max(edge,Math.abs(foot.z)),Math.max(edge,Math.abs(foot.z)))
     if((f||r)&&!(Math.abs(nx-x)<1.04&&Math.abs(nz-z)<.5)){
       let y=2.69
       if(Math.abs(nz)>2.70){
         ray.ray.origin.set(nx,foot.y-1.1,nz)
         ray.far=1.26
         const hit=ray.intersectObject(land.children[center(nx)+17].getObjectByName("fans"),true)[0]
         y=hit?hit.point.y:NaN
       }
       if(Math.abs(y+1.65-foot.y)<.56) foot.set(nx,y+1.65,nz)
     }
     camera.position.copy(foot)
     camera.lookAt(look.set(u,Math.tan(pitch),v).add(foot))
   }
   const offset=camera.position.x-sun.target.position.x
   if(Math.abs(offset)>5){sun.target.position.x+=offset;sun.position.x+=offset}
   render()
 }
 change('view')
 document.querySelector('nav').hidden=false
 controls.addEventListener('change',render)
 addEventListener('resize',()=>{renderer.setSize(innerWidth,innerHeight);camera.aspect=innerWidth/innerHeight;camera.updateProjectionMatrix();if(controls.enabled)change(mode);else render()})
 requestAnimationFrame(frame)
}
start().catch(e=>{console.error(e);$('status').textContent='Could not load Dove Wash. Reload to retry.'})
