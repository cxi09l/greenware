import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import * as T from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js'
import { createFigureRider } from '../src/dove-figure.js'

// CPU-only. Decode geometry and joint tracks from the staged GLB, with an
// empty texture in place of each embedded image. No canvas or WebGL context.
const bytes=readFileSync(new URL('../public/models/figure-16a5ee826075.glb',import.meta.url))
const gltf=await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
  .register(()=>({name:'EXT_texture_webp',loadTexture:()=>Promise.resolve(new T.Texture())}))
  .parseAsync(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength),'')
const {root,poseRide,poseWalk,poseMount}=createFigureRider(gltf)
const V=T.Vector3
const joint=name=>root.getObjectByName(name)
const position=name=>joint(name).getWorldPosition(new V())
const sides=[[-1,'left','right'],[1,'right','left']]
const update=()=>root.updateMatrixWorld(true)

function points(mesh,visit){
  const v=new V()
  for(let i=0;i<mesh.geometry.attributes.position.count;i++){
    mesh.getVertexPosition(i,v).applyMatrix4(mesh.matrixWorld)
    visit(v,i)
  }
}

const bones=[]
root.traverse(o=>{if(o.isBone)bones.push(o)})
const snapshot=()=>bones.map(b=>b.matrixWorld.clone())
function compare(expected,label){
  for(const [i,b] of bones.entries()){
    const target=expected[i].elements
    const delta=Math.max(...b.matrixWorld.elements.map((x,k)=>Math.abs(x-target[k])))
    assert.ok(delta<1e-6,label+' '+b.name+' error '+delta)
  }
}
function mount(t,side){poseMount({t,side});update()}

test('At either curb the fixed bike origin joins the exact idle and seated skeletons',()=>{
  assert.ok(bones.length>20)
  poseRide({})
  update()
  const seated=snapshot()
  poseWalk({phase:0,blend:0})
  update()
  const standing=snapshot()
  for(const [side] of sides){
    const offset=new T.Matrix4().makeTranslation(-.37,0,.55*side)
    mount(0,side)
    compare(standing.map(m=>m.clone().premultiply(offset)),'stand')
    assert.equal(root.position.length(),0)
    mount(1,side)
    compare(seated,'seat')
  }
})

test('Mount and dismount retrace both sides without knee, elbow or wrist flips',()=>{
  for(const [side] of sides){
    const sequence=[]
    const limbs=bones.filter(b=>/_(upper_arm|lower_arm|hand|upper_leg|lower_leg|foot)$/.test(b.name))
    assert.equal(limbs.length,12)
    let prev
    for(let i=0;i<=240;i++){
      mount(i/240,side)
      if(i%10===0)sequence.push(snapshot())
      for(const [j,b] of limbs.entries()){
        if(prev)assert.ok(b.quaternion.angleTo(prev[j])<.25,b.name+' at '+i)
      }
      prev=limbs.map(b=>b.quaternion.clone())
    }
    for(let i=24;i>=0;i--){
      mount(i/24,side)
      compare(sequence[i],'dismount at '+i)
    }
  }
})

test('Reach both grips before crossing, keep one leg supported, settle onto both pegs',()=>{
  const boot=prefix=>[position(prefix+'_foot'),position(prefix+'_toes')]
  function planted(label,ref,t,epsilon=1e-5){
    for(const [i,point] of boot(label).entries()){
      assert.ok(point.distanceTo(ref[i])<epsilon,label+' slip at '+t)
    }
  }
  for(const [side,near,far] of sides){
    mount(0,side)
    const curb=boot(near)
    mount(.19,side)
    const push=boot(far)
    poseRide()
    update()
    const support=boot(near),landing=boot(far)
    for(let i=0;i<=200;i++){
      const t=i/200
      mount(t,side)
      if(t<=.135)planted(near,curb,t,.002)
      if(t>=.135&&t<=.343)planted(far,push,t)
      if(t>=.326)planted(near,support,t)
      if(t>=.922)planted(far,landing,t)
      for(const [label,z,start] of [[near,side,.259],[far,-side,.365]]){
        if(t<start)continue
        const grip=new V(.038*z,.102,.004).applyMatrix4(joint(label+'_hand').matrixWorld)
        assert.ok(grip.distanceTo(new V(.30,1.11,.32*z))<1e-5,label+' grip at '+t)
      }
      if(i===124){
        const hip=position('hips'),heel=position(far+'_foot')
        assert.ok(hip.y>1.17&&hip.z*side>0&&hip.z*side<.14)
        assert.ok(heel.x<-.95&&Math.abs(heel.z)<.05)
      }
    }
  }
})

test('Skinned sole clears the rear cowl and saddle on both arcs',()=>{
  const mesh=joint('work_boots_1')
  for(const [side] of sides){
    poseWalk({phase:0,blend:0})
    update()
    const swinging=[]
    points(mesh,(p,i)=>{if(p.z*side<0)swinging.push(i)})
    assert.ok(swinging.length>0)
    const p=new V()
    let crossed=false
    for(let i=0;i<=100;i++){
      mount(i/100,side)
      let low=Infinity
      for(const id of swinging){
        mesh.getVertexPosition(id,p).applyMatrix4(mesh.matrixWorld)
        low=Math.min(low,p.y)
        if(Math.abs(p.z)<.16&&p.x>-.84&&p.x<-.09){
          assert.ok(p.y>.94,'saddle collision at '+i)
        }
        if(Math.abs(p.z)<.02&&p.x<-.84)crossed=true
      }
      if(i>=14&&i<=34)assert.ok(Math.abs(low)<.003,'support boot at '+i)
      if(i===62)assert.ok(low>1,'swing height')
    }
    assert.ok(crossed)
  }
})


test('Swing knee bends toward the toes throughout the saddle crossing',()=>{
  for(const [side,,far] of sides)for(let i=0;i<=120;i++){
    const t=.41+.46*i/120
    mount(t,side)
    const hip=position(far+'_upper_leg'),ankle=position(far+'_foot')
    const axis=ankle.clone().sub(hip).normalize()
    const bend=position(far+'_lower_leg').sub(hip)
    bend.addScaledVector(axis,-bend.dot(axis))
    const forward=position(far+'_toes').sub(ankle).normalize()
    assert.ok(bend.dot(forward)>.01,far+' knee folding back at '+t)
  }
})
