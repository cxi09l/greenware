"""Light the actual exported capital ship in a blue studio. No model edits."""
from math import radians, sin, cos
from pathlib import Path
import sys
import numpy as np

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'importers'/x) for x in ('shared','greenware-blender')]
from greenware_blender.importer import import_bundle

source, output, size, spp, *shots=sys.argv[sys.argv.index('--')+1:]
assert bpy.app.background and not bpy.data.filepath
folder=Path(output).resolve()
folder.mkdir(parents=True,exist_ok=True)
scene=bpy.context.scene
for ob in list(scene.objects): bpy.data.objects.remove(ob,do_unlink=True)
scene.render.engine='CYCLES'
scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG'
scene.render.image_settings.color_mode='RGB'
scene.cycles.samples=int(spp)
scene.cycles.max_bounces=5
scene.cycles.diffuse_bounces=3
scene.cycles.glossy_bounces=3
scene.cycles.use_denoising=True
scene.cycles.adaptive_threshold=.018
scene.cycles.sample_clamp_indirect=7.
scene.view_settings.view_transform='AgX'
scene.view_settings.look='AgX - High Contrast'
scene.view_settings.exposure=-.17
gpu=bpy.context.preferences.addons['cycles'].preferences
gpu.compute_device_type='OPTIX'
gpu.get_devices()
if any(d.type=='OPTIX' for d in gpu.devices):
    for d in gpu.devices:d.use=d.type=='OPTIX'
    scene.cycles.device='GPU'

vessel=import_bundle(str(Path(source).resolve()))
v=[]
for ob in vessel.all_objects:
    if ob.type!='MESH' or ob.hide_render: continue
    pts=np.empty(len(ob.data.vertices)*3,'f4')
    ob.data.vertices.foreach_get('co',pts)
    a=np.asarray(ob.matrix_world)
    v.append(pts.reshape(-1,3)@a[:3,:3].T+a[:3,3])
v=np.concatenate(v)
print('Bounds of imported vessel',v.min(0),v.max(0))
scene.world.use_nodes=True
w=scene.world.node_tree
bg=w.nodes.get('Background')
direction=w.nodes.new('ShaderNodeTexCoord')
alt=w.nodes.new('ShaderNodeSeparateXYZ')
w.links.new(direction.outputs['Generated'],alt.inputs[0])
s=w.nodes.new('ShaderNodeMapRange')
s.inputs[1].default_value=-1.
s.inputs[2].default_value=1.
w.links.new(alt.outputs[2],s.inputs[0])
tint=w.nodes.new('ShaderNodeValToRGB')
r=tint.color_ramp
r.elements[0].color=(.06,.25,.54,1)
r.elements[1].color=(.025,.056,.120,1)
for p,c in ((.3,(.12,.42,.86)),(.425,(.35,.76,1.59)),(.49,(.015,.041,.089)),
            (.6,(.006,.024,.052)),(.87,(.055,.12,.24))):
    r.elements.new(p).color=(*c,1.)
w.links.new(s.outputs[0],tint.inputs[0])
atmos=w.nodes.new('ShaderNodeMixRGB')
path=w.nodes.new('ShaderNodeLightPath')
w.links.new(path.outputs['Is Camera Ray'],atmos.inputs[0])
w.links.new(tint.outputs[0],atmos.inputs[1])
atmos.inputs[2].default_value=(.008,.020,.043,1.)
w.links.new(atmos.outputs[0],bg.inputs[0])


def item(n,d,at,focus):
    o=bpy.data.objects.new(n,d)
    scene.collection.objects.link(o)
    o.location=Vector(at)
    o.rotation_euler=(Vector(focus)-o.location).to_track_quat('-Z','Y').to_euler()
    return o


def light(n,p,power,col,scale=0.,aim=(0.,0.,0.)):
    d=bpy.data.lights.new(n,'AREA' if scale else 'SUN')
    if not scale:d.angle=radians(.85)
    else:
        d.shape='RECTANGLE'
        d.size=scale
        d.size_y=scale*3.5
    d.color=col
    d.energy=power
    item(n,d,p,aim)


light('Sun',(-2200,-1200,1460),8.22,(1.,.856,.693))
light('Earth',(1300,0,-1400),.48,(.23,.56,1.))
light('Corona',(1700,1800,1000),1.42,(.74,.87,1.))
light('Port',(-900,0,300),2.e7,(1.,.76,.45),800)
light('Rim',(700,50,500),3.7e6,(.47,.69,1.),310)
camera=bpy.data.cameras.new('Flight')
view=scene.camera=item('Flight',camera,(0,-1,0),(0,0,0))
camera.clip_start=1.
camera.clip_end=90000.
camera.sensor_width=36
camera.sensor_fit='HORIZONTAL'

FRAMES={
    'approach':(47.,17.,66.,1.82,None),
    'profile':(64.,13.,73.,2.12,None),
    'transit':(53.,18.,83.,1.78,None),
    'blade':(37.,23.,66.,1.72,None),
    'orbit':(130.,19.,48.,1.68,None),
    'tower':(56.,18.,72.,1.78,((0,535,184),876)),
    'nave':(63.,-9.,65.,1.91,((0,115,58),918)),
    'stern':(180.,1.,70.,1.7,None),
    'prow':(26.,11.,42.,1.71,((0,-488,40),557)),
}
for name in shots:
    az,el,lens,aspect,manual=FRAMES[name]
    a,b=radians(az),radians(el)
    axis=np.array([sin(a)*cos(b),-cos(a)*cos(b),sin(b)])
    right=np.array([cos(a),sin(a),0])
    up=np.cross(axis,right)
    target=np.array([0.,0.,25.])
    if manual:target,dist=manual
    else:
        # Centre the projected outline rather than the bounding box.
        q=np.stack((right,up,axis),-1)
        cloud=v@q
        for _ in range(7):
            p=cloud-target@q
            d=np.maximum(np.abs(p[:,0]),np.abs(p[:,1])*aspect)
            dist=(d*lens/16.8+p[:,2]).max()
            xy=p[:,:2]/(dist-p[:,2:])
            shift=(xy.min(0)+xy.max(0))*.46*dist
            target+=shift[0]*right+shift[1]*up
    view.location=Vector(target+axis*dist)
    view.rotation_euler=(Vector(target)-view.location).to_track_quat('-Z','Y').to_euler()
    camera.lens=lens
    print(name,'camera',list(view.location),'target',list(target))
    scene.render.resolution_x=int(size)
    scene.render.resolution_y=round(int(size)/aspect)
    scene.render.filepath=str(folder/(name+'.png'))
    bpy.ops.render.render(write_still=True)
