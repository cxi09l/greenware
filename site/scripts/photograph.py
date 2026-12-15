"""Light one assembled Greenware scene with the installed Blender helper."""
import sys
from pathlib import Path
from math import radians, tan

import bpy
from mathutils import Vector

assert bpy.app.background and not bpy.data.filepath
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'importers'/x) for x in ('shared','greenware-blender')]
from greenware_blender.importer import import_bundle

source, folder, width, samples, *shots = sys.argv[sys.argv.index('--')+1:]
folder = Path(folder).resolve()
folder.mkdir(parents=True,exist_ok=True)
scene = bpy.context.scene
for obj in list(scene.objects):
    bpy.data.objects.remove(obj,do_unlink=True)
scene.render.engine = 'CYCLES'
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGB'
scene.cycles.samples = int(samples)
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 7
scene.cycles.diffuse_bounces = 4
scene.cycles.glossy_bounces = 4
scene.cycles.volume_bounces = 1
scene.cycles.sample_clamp_indirect = 6.0
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = .011
scene.view_settings.view_transform = 'AgX'
scene.view_settings.look = 'AgX - High Contrast'
scene.view_settings.exposure = -.46
prefs = bpy.context.preferences.addons['cycles'].preferences
prefs.compute_device_type = 'OPTIX'
prefs.get_devices()
if any(d.type=='OPTIX' for d in prefs.devices):
    for d in prefs.devices:
        d.use = d.type=='OPTIX'
    scene.cycles.device = 'GPU'
gallery = import_bundle(str(Path(source).resolve()))
print('Gallery objects',len(gallery.all_objects))
scene.world.use_nodes=True
world=scene.world.node_tree
bg = world.nodes['Background']
bg.inputs[1].default_value = 2.24
direction = world.nodes.new('ShaderNodeTexCoord')
alt = world.nodes.new('ShaderNodeSeparateXYZ')
world.links.new(direction.outputs['Generated'], alt.inputs[0])
scale = world.nodes.new('ShaderNodeMapRange')
scale.inputs['From Min'].default_value = -.42
scale.inputs['From Max'].default_value = .98
world.links.new(alt.outputs[2],scale.inputs[0])
sky = world.nodes.new('ShaderNodeValToRGB')
ramp = sky.color_ramp
ramp.elements[0].color = (.11,.23,.26,1.)
ramp.elements[1].color = (.24,.48,1.1,1.)
for p, c in ((.28,(.5,.7,.87)), (.302,(1.6,1.52,1.29)), (.43,(1.25,1.34,1.5))):
    ramp.elements.new(p).color = (*c,1.)
world.links.new(scale.outputs[0],sky.inputs[0])
world.links.new(sky.outputs[0], bg.inputs[0])


def item(label,data,loc,focus=(0,0,0)):
    o = bpy.data.objects.new(label,data)
    scene.collection.objects.link(o)
    o.location = Vector(loc)
    o.rotation_euler = (Vector(focus)-o.location).to_track_quat('-Z','Y').to_euler()
    return o


def area(loc,focus,w,h,power,tint):
    lamp = bpy.data.lights.new('bounce','AREA')
    lamp.energy = power
    lamp.color = tint
    lamp.shape = 'RECTANGLE'
    lamp.size = w
    lamp.size_y = h
    return item('bounce',lamp,loc,focus)


sun = bpy.data.lights.new('Afternoon','SUN')
sun.energy = 89
sun.angle = radians(.84)
sun.color = (1.,.785,.535)
item('Sun',sun,(50,-16,26.05))
# Approximate the broad penumbra of the glazing by the actual apertures.
for s in (-1,1):
    for y in (-17.5,-10.5,-3.5,3.5,10.5,17.5):
        area((s*13.95,y,9.35),(0,y-1.0,4.0),3.6,3.5,
             95 if s==1 else 52,(1.,.78,.55) if s==1 else (.52,.70,1.))
area((0,20.6,10.9),(0,11,6.3),7,6,820,(1.,.75,.40))
area((0,-20.75,8),(0,0,3),7,8,434,(.68,.79,1.0))
area((-6.,5.1,10.),(0,12.,7.),1.,5,265,(1.,.72,.38))

# Bounded participating air. It has no solid surface or environment geometry.
bpy.ops.mesh.primitive_cube_add(size=2,location=(0,0,11.75))
air = bpy.context.object
air.name = 'Ray bounds'
air.scale = (14.1,21.1,11.9)
m = bpy.data.materials.new('Trace of mist')
m.use_nodes = True
nt = m.node_tree
nt.nodes.clear()
scatter = nt.nodes.new('ShaderNodeVolumeScatter')
scatter.inputs['Density'].default_value=.0036
scatter.inputs['Anisotropy'].default_value=.30
scatter.inputs['Color'].default_value=(.87,.83,.75,1.)
out = nt.nodes.new('ShaderNodeOutputMaterial')
nt.links.new(scatter.outputs[0],out.inputs['Volume'])
air.data.materials.append(m)

FRAMES = {
    'threshold': ((0,-19.95,2.471),(0,9.60,6.93),62,1200/788),
    'chancel': ((0,-13.75,1.4),(0,11.4,6.84),42,1.79),
    'folio': ((0,-14.9,1.40),(0,11.5,6.90),58,1.84),
    'piazza': ((0,-14.1,1.44),(0,11.5,6.50),54,1.80),
    'instrument': ((.13,.54,5.8),(0,12.,7.5),52,1.7),
    'axis': ((0,-15.86,1.33),(0,11.5,6.54),53,1.82),
    'low': ((0,-16.25,1.08),(0,11.5,6.31),46,2.07),
    'guardian': ((-3.43,-10.07,2.55),(-6.31,-6.52,3.24),38,1.67),
    'wing': ((-3.43,2.06,3.76),(-5.85,8.33,5.20),43,1.67),
    'aisle': ((1.73,-12.37,2.01),(-2.3,11.5,6.74),60,1.67),
    'wide': ((0,-17.09,1.39),(0,11.5,6.73),50.6,1.87),
    'portrait': ((-.9,-2.2,1.95),(.28,12.5,7.65),72,.88),
    'detail': ((-3.16,5.43,8.70),(0,12.,7.83),37,1.55),
    'cover': ((0,-18.62,1.55),(0,11.5,7.21),58.2,1.32),
    'hero': ((0,-17.8,1.63),(0,11.5,6.7),51,1.59),
    'clock': ((-3.2,.16,1.89),(.26,12.46,7.8),57,1.59),
    'dial': ((-3.84,5.79,8.72),(0,12.,7.88),44,1.66),
    'solar': ((.68,7.04,7.62),(0,12.,7.81),38,1.6),
    'stone': ((-4.08,-10.4,2.61),(-6,-5.72,2.78),36,1.6),
    'quay': ((26.,-51.,10.),(0,-6.,10.),44,1.6),
}
camera = bpy.data.cameras.new('Gallery')
scene.camera = item('Gallery',camera,(0,-1,0))
camera.clip_start = .025
camera.clip_end = 3000.
camera.sensor_fit = 'HORIZONTAL'
camera.sensor_width = 36.
for shot in shots:
    pos, aim, vfov, aspect = FRAMES[shot]
    scene.camera.location = Vector(pos)
    scene.camera.rotation_euler=(Vector(aim)-Vector(pos)).to_track_quat('-Z','Y').to_euler()
    camera.lens = camera.sensor_width/(2*tan(radians(vfov/2))*aspect)
    scene.render.resolution_x = int(width)
    scene.render.resolution_y = round(int(width)/aspect)
    scene.render.filepath=str(folder/(shot+'.png'))
    bpy.ops.render.render(write_still=True)
