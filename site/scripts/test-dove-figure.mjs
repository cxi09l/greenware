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
const {root,poseRide,poseWalk}=createFigureRider(gltf)
const V=T.Vector3
const joint=name=>root.getObjectByName(name)
const position=name=>joint(name).getWorldPosition(new V())
const sides=[['left',1],['right',-1]]
const update=()=>root.updateMatrixWorld(true)

function points(mesh,visit){
  const v=new V()
  for(let i=0;i<mesh.geometry.attributes.position.count;i++){
    mesh.getVertexPosition(i,v).applyMatrix4(mesh.matrixWorld)
    visit(v)
  }
}

test('The supplied rig tracks the swept grips and pegs under lean, tuck and braking',()=>{
  assert.equal(root.children[0],gltf.scene)
  const skinned=[]
  root.traverse(o=>{if(o.isSkinnedMesh)skinned.push(o)})
  assert.equal(skinned.length,14)
  const bootContact={}
  poseWalk({blend:0})
  update()
  // Derive neutral sole offsets from the embedded joint rest transformations.
  for(const [side,s] of sides){
    const bone=joint(side+'_foot')
    const bind=skinned[0].skeleton
    const inv=bind.boneInverses[bind.bones.indexOf(bone)]
    bootContact[side]=new V(-.012*s,-.113,.084).applyQuaternion(
      new T.Quaternion().setFromRotationMatrix(inv))
  }
  poseRide()
  update()
  const chest=position('upper_chest'),head=position('head')
  for(const roll of [-.4,-.192,0,.192,.4]){
    for(const speed of [0,12,24,36]){
      for(const brake of [0,.5,1]){
        poseRide({roll,speed,brake})
        update()
        for(const [side,s] of sides){
          const grip=new V(-.038*s,.102,.004).applyMatrix4(joint(side+'_hand').matrixWorld)
          const pad=bootContact[side].clone().applyMatrix4(joint(side+'_foot').matrixWorld)
          assert.ok(grip.distanceTo(new V(.3,1.11,-s*.32))<.0001,'grip '+side)
          assert.ok(pad.distanceTo(new V(-.174,.401,-s*.22))<.0001,'peg '+side)
          assert.ok(position(side+'_lower_leg').z*(-s)>.25)
          assert.ok(position(side+'_lower_arm').z*(-s)>.21)
        }
      }
    }
  }
  assert.ok(position('head').distanceTo(head)>.075)
  assert.ok(position('upper_chest').distanceTo(chest)>.045)
})

test('Deformed boot tread contacts both pegs and seated trousers reach the saddle',()=>{
  for(const roll of [-.192,0,.192]){
    poseRide({speed:24,roll})
    update()
    const sole=[Infinity,Infinity]
    points(joint('work_boots_1'),v=>{
      if(Math.abs(v.x+.174)<.014&&Math.abs(v.z)>.175&&Math.abs(v.z)<.264){
        const i=Number(v.z>0)
        sole[i]=Math.min(sole[i],v.y)
      }
    })
    assert.ok(sole.every(y=>Math.abs(y-.4)<.005))
    let seat=Infinity
    points(joint('cargo_1'),v=>{
      if(Math.abs(v.x+.29)<.06&&Math.abs(v.z)<.045)seat=Math.min(seat,v.y)
    })
    assert.ok(Math.abs(seat-.83)<.016)
  }
})

test('Authored footfalls stay grounded and phase matches each gait during flat stance',()=>{
  for(const [run,stride,times] of [[0,1.21,[.13,.18,.23,.28,.31]],[1,2.04,[.07,.095,.12,.145]]]){
    for(const [side,s] of sides){
      let plant
      for(const t of times){
        poseWalk({phase:(t+(s<0?.5:0))*2*Math.PI,blend:1,run})
        update()
        const foot=position(side+'_foot')
        foot.x+=t*stride
        plant??=foot
        assert.ok(foot.distanceTo(plant)<.002,side+' stance')
        let ground=Infinity
        points(joint('work_boots_1'),v=>{if(v.z*s<0)ground=Math.min(ground,v.y)})
        assert.ok(Math.abs(ground)<.001)
      }
    }
  }
})

test('Switching modes and moving the host does not accumulate joint changes',()=>{
  const parent=new T.Group()
  parent.add(root)
  const state={phase:-.41,blend:.84,run:.23}
  poseWalk(state)
  const original=position('left_hand')
  poseRide({roll:.19,speed:29,brake:.6})
  parent.rotation.set(.13,.78,0)
  parent.position.set(-100,2,1.3)
  poseWalk({...state,phase:state.phase+2*Math.PI})
  parent.updateMatrixWorld(true)
  assert.ok(position('left_hand').distanceTo(original.applyMatrix4(parent.matrixWorld))<1e-5)
  poseRide()
  parent.updateMatrixWorld(true)
  const grip=new V(-.038,.102,.004).applyMatrix4(joint('left_hand').matrixWorld)
  assert.ok(grip.distanceTo(new V(.3,1.11,-.32).applyMatrix4(parent.matrixWorld))<.0001)
  parent.remove(root)
})


import {cockpitArms,facing} from '../src/dove-arms.js'

test('First person retains both skinned grips, hides eyes and restores the complete model',()=>{
  const meshes=[]
  gltf.scene.traverse(o=>{if(o.isSkinnedMesh)meshes.push(o)})
  const original=meshes.map(o=>o.geometry)
  const set=cockpitArms(gltf.scene)
  set(true)
  const hands=new Set()
  for (const o of meshes.filter(o=>o.visible)){
    const {skinIndex,skinWeight}=o.geometry.attributes
    for(const i of o.geometry.index.array){
      for(let j=0;j<4;j++){
        if(skinWeight.getComponent(i,j)<.5)continue
        const name=o.skeleton.bones[skinIndex.getComponent(i,j)].name
        if(name.endsWith('_hand'))hands.add(name)
        assert.ok(!name.endsWith('_eye') && name!=='head')
      }
    }
  }
  assert.deepEqual([...hands].sort(),['left_hand','right_hand'])
  set(false)
  meshes.forEach((o,i)=>assert.ok(o.visible && o.geometry===original[i]))
})

test('Walk facing follows left, right, back and diagonals independently of the camera',()=>{
  for(const [dx,dz] of [[0,-1],[0,1],[-1,0],[1,1],[-1,-1]]){
    const a=facing(0,dx,dz,1)
    assert.ok(Math.abs(Math.sin(a)-dz/Math.hypot(dx,dz))<.001)
    assert.ok(Math.abs(Math.cos(a)-dx/Math.hypot(dx,dz))<.001)
    assert.equal(facing(a,0,0,1),a)
  }
})
