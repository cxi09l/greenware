import {
  ACESFilmicToneMapping, AnimationMixer, Box3, Color, DirectionalLight, HemisphereLight, Material, Mesh,
  MeshStandardMaterial, PerspectiveCamera, PMREMGenerator, Scene, Vector3, WebGLRenderer
} from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { disposeTree } from './graphics'
import { modelBytes } from './model-bytes'
import { pick } from './ui'

export type ModelView = { moves:string, play(on:boolean):void, toggle():void, reset():void, fit():void, dispose():void }
const shots:Record<string,number[]> = {
  'saltline/saltline.scene.gw.py':[3.18,2.4,6.18,.95,1.66,-.49,40],
  'dove/dove.scene.gw.py':[3.65,2.38,15.48,-3.49,2.97,5.35,46],
  'lakeside/lakeside.scene.gw.py':[2.6,6,15,3.88,3.03,1.8,32],
  'market/market.scene.gw.py':[0,3.55,8.9,0,1.97,-.1,41],
  'slipway/slipway.scene.gw.py':[6,4.1,-7,0,1,0,42],
  'flyway/flyway.scene.gw.py':[-5,4.8,10,1,3.15,0,42],
  'clementine/clementine.scene.gw.py':[.6,2.75,9,0,1.7,-1,40],
  'berth/berth.scene.gw.py':[1200,1150,1950,-230,0,-100,43],
  'gallery/tides.scene.gw.py':[0,2,14.32,0,4,0,60],
  'pumpvault/pumpvault.scene.gw.py':[0,2.9,7,0,2.4,-7,55],
  'aurora_pass/summit.scene.gw.py':[2.3,1.95,6.92,.226,1.13,-.4,43],
  'frostwater/lagoon.scene.gw.py':[-4,1.56,5.6,.3,1.35,-.25,39],
  'ridge_lake/ridge_lake.scene.gw.py':[-6,5.2,11,1.5,3.4,-2,43],
}
export async function openModel(media:{model:string|string[],part:string},path:string,signal:AbortSignal):Promise<ModelView> {
  const loaded=await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).parseAsync(await modelBytes(media.model,signal),'')
  const root=loaded.scene
  let selected=root
  if (media.part) {
    // Find a whole placement, including multi-material primitives and children.
    const {nodes,meshes}=loaded.parser.json
    const i=nodes.findIndex((n:{mesh:number})=>meshes[n.mesh]?.name===media.part)
    if (i<0) {disposeTree(root);throw Error('Unknown scene part')}
    selected=await loaded.parser.getDependency('node',i)
  }
  if (signal.aborted) {disposeTree(root);signal.throwIfAborted()}
  const canvas=pick<HTMLCanvasElement>('canvas')
  const renderer=new WebGLRenderer({canvas,antialias:true})
  renderer.setPixelRatio(Math.min(2,devicePixelRatio))
  renderer.toneMapping=ACESFilmicToneMapping
  renderer.toneMappingExposure=1.1
  const scene=new Scene(), camera=new PerspectiveCamera()
  const controls=new OrbitControls(camera,canvas)
  const room=new RoomEnvironment(), pm=new PMREMGenerator(renderer)
  const environment=pm.fromScene(room,.04)
  scene.environment=environment.texture
  scene.environmentIntensity=.46
  room.dispose();pm.dispose()
  scene.background=new Color(path.endsWith('.scene.gw.py')?0xc2d6e5:0x999da0)
  const sun=new DirectionalLight(0xffe7c9,2.5)
  sun.position.set(-4,7,3)
  scene.add(root,sun,new HemisphereLight(0xfff8ec,0xb5c6e6,1.14))
  root.updateMatrixWorld(true)
  const meshes=new Set<Mesh>(),materials=new Set<Material>()
  selected.traverse(o=>{if(o instanceof Mesh) meshes.add(o)})
  root.traverse(o=>{
    if(!(o instanceof Mesh))return
    o.visible=meshes.has(o)
    if(o.visible) o.onBeforeRender=(_renderer,_scene,_camera,_geometry,m)=>{materials.add(m)}
  })
  const bounds=new Box3().setFromObject(selected,true)
  const centre=bounds.getCenter(new Vector3()),radius=bounds.getSize(new Vector3()).length()/2
  const fmt=(x:number)=>x.toLocaleString('en-US')
  let wire=false, last=''
  function draw(){
    materials.clear()
    renderer.info.reset()
    renderer.render(scene,camera)
    const {calls,triangles,lines}=renderer.info.render
    pick('#draws').textContent=fmt(calls)
    pick('#triangles').textContent=fmt(triangles)
    pick('#count').textContent=fmt(materials.size)
    pick('#mode').textContent=wire
      ? 'Wireframe pass · '+fmt(lines)+' lines. Switch back to see shaded triangle counts.'
      : 'Shaded pass · Submitted geometry in this camera view. No shadow or post-processing passes.'
    const names=[...materials].map(m=>m.name||'Unnamed').sort()
    if(JSON.stringify(names)!==last){
      last=JSON.stringify(names)
      pick('#materials').replaceChildren(...names.map(name=>{
        const li=document.createElement('li');li.textContent=name;return li
      }))
    }
  }
  function resize(){
    const w=canvas.clientWidth,h=canvas.clientHeight
    if (!w || !h) return
    renderer.setSize(w,h,false)
    camera.aspect=w/h
    camera.updateProjectionMatrix()
    draw()
  }
  function frame(initial:boolean){
    const shot=initial&&shots[path]
    camera.near=radius/2000
    // Some scenes are pictured from inside, with walls close by.
    if(shot) camera.near=Math.min(camera.near,Math.hypot(shot[0]-shot[3],shot[1]-shot[4],shot[2]-shot[5])/50)
    camera.far=radius*160
    camera.fov=shot?shot[6]:36
    if (shot){
      camera.position.fromArray(shot)
      controls.target.fromArray(shot,3)
    } else {
      controls.target.copy(centre)
      const d=radius*1.015/Math.sin(Math.atan(Math.tan(Math.PI/10)*Math.min(1,camera.aspect)))
      camera.position.set(.53,.38,.85).normalize().multiplyScalar(d).add(centre)
    }
    camera.updateProjectionMatrix()
    controls.update()
    draw()
  }
  controls.addEventListener('change',draw)
  const observer=new ResizeObserver(resize)
  resize();frame(true);observer.observe(canvas)
  const mixer=new AnimationMixer(root), clip=media.part?undefined:loaded.animations[0]
  let before=0
  function step(now:number){
    mixer.update(before?Math.min(.05,(now-before)/1000):0)
    before=now
    draw()
  }
  // A moving figure leaves the bounds it was measured in.
  if(clip) for(const o of meshes) o.frustumCulled=false
  return {
    // A joint test holds the rest pose for its first seconds, so say what it is.
    moves:!clip?'':clip.name==='test'?'Play joint test':'Play motion',
    play(on){
      before=0
      if(on) mixer.clipAction(clip!).play()
      else mixer.stopAllAction()
      renderer.setAnimationLoop(on?step:null)
      if(!on) draw()
    },
    fit:()=>frame(false), reset:()=>frame(true),
    toggle(){
      wire=!wire
      pick('#wire').setAttribute('aria-pressed',String(wire))
      for(const obj of meshes) for(const m of [obj.material].flat()) {
        if(m instanceof MeshStandardMaterial || 'wireframe' in m) m.wireframe=wire
      }
      draw()
    },
    dispose(){
      renderer.setAnimationLoop(null)
      mixer.stopAllAction()
      observer.disconnect()
      controls.dispose()
      disposeTree(root)
      environment.dispose()
      renderer.dispose()
    }
  }
}
