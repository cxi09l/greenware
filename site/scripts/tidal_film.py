"""Fly from the strait through the south gate to the solar clock in one take.

Use Blender in factory background mode under the drawing queue. Pass the
Greenware scene bundle, matching equirectangular sky, output folder and desired
zero-based frames after "--". --check tests the actual imported surfaces only.
Use --portrait for the native vertical camera with a steeper bow match.
"""
import argparse
import json
import sys
from math import atan, cos, degrees, radians, sin, tan
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
FPS = 24
COUNT = 444
EYE = (0., 12., 7.745)
CHAPTER = radians(41.)
RANGE = 10.27
RIM = 3.837 + .095 / 2 + .016
LAST_LENS = degrees(2 * atan(RIM / (.65 * RANGE)))

# Frame, camera, aim, vertical field of view, bank, exposure in stops. The
# path grazes the sheltered southwest quay, passes the open doors below
# the arch and rises beside the western lion. The chapter ring is face-on
# at the end, with its gold lip filling 65 percent of the picture height.
MARKS = (
    (0,   (-24.6, -69.8, 3.2), (-.8, -20.4, 7.8), 47, 0, -2.35),
    (53,  (-15.1, -57.4, .31), (-1.9, -20.4, 7.98), 49, 2.45, -2.35),
    (95,  (-5.7, -45.9, .56), (-1.01, -20.2, 7.1), 51, 2.2, -2.33),
    (127, (-1.14, -35.6, 1.48), (-.23, -17.4, 5.2), 52, .65, -2.17),
    (156, (-.06, -26.4, 2.27), (0., -6.4, 5.27), 55, 0, -1.74),
    (188, (0., -17.8, 1.63), (0., 11.5, 6.7), 51, 0, -.53),
    (219, (-.72, -11.08, 1.45), (.28, 11.56, 6.39), 50, -.72, -.43),
    (252, (-2.46, -4.93, 2.53), (.19, 11.77, 7.02), 49, -1.58, -.47),
    (288, (-3.95, .47, 4.92), (.08, 11.91, 7.57), 49, -.62, -.56),
    (323, (-3.5, 3.67, 6.99), EYE, 52, 1.71, -.59),
    (359, (-.63, 5.29, 8.65), EYE, 56, 2.34, -.63),
    (396, (3.97, 5.53, 8.97), EYE, 59, 1.47, -.68),
    (425, (6.23, 4.64, 8.09), EYE, 60, .34, -.67),
    (443, (RANGE * sin(CHAPTER), 12 - RANGE * cos(CHAPTER), EYE[2]), EYE, LAST_LENS, 0, -.67),
)


# The upright frame takes a longer run over the swell so the cupolas can
# enter together. Hold the axis through the doorway, turn past the west
# guardian and keep a wider arc to preserve the full brass circle.
PORTRAIT_RANGE = 11.15
PORTRAIT_LENS = degrees(2 * atan(RIM / (.65 * (9/16) * PORTRAIT_RANGE)))
PORTRAIT = (
    (0,   (-34.1, -85.6, 2.4), (-1.3, -20.4, 7.7), 55.75, 0, -2.35),
    (51,  (-18.1, -63.7, .29), (-1.5, -20.4, 8.14), 68, 1.25, -2.35),
    (89,  (-4.75, -48.4, .48), (-.43, -20.7, 7.94), 84, 1.07, -2.33),
    (127, (-.86, -34.1, 1.38), (-.04, -20.3, 5.94), 81, .28, -2.17),
    (154, (-.06, -26.4, 2.18), (0., -13.5, 5.33), 82, 0, -1.74),
    (173, (-.09, -21.57, 1.75), (-.53, -4.61, 5.18), 90, -.32, -.91),
    (189, (-.76, -17.91, 1.55), (-3.04, -5.71, 4.55), 87, -.79, -.53),
    (210, (-2.24, -13.57, 1.44), (-4.14, -5.12, 3.89), 80, -1.5, -.43),
    (230, (-2.72, -9.79, 1.79), (-3.07, 1.15, 4.28), 74, -1.84, -.45),
    (255, (-3.6, -5.64, 2.69), (-.27, 10.64, 6.78), 72, -1.08, -.49),
    (288, (-5.02, -2.03, 4.91), (.08, 11.89, 7.62), 73, .03, -.56),
    (323, (-4.34, -.42, 6.99), EYE, 76, 1.71, -.59),
    (359, (-.65, -.56, 8.65), EYE, 79, 2.34, -.63),
    (396, (4.02, .48, 8.97), EYE, 82, 1.47, -.68),
    (425, (6.7, 2.65, 8.09), EYE, 85, .34, -.67),
    (443, (PORTRAIT_RANGE * sin(CHAPTER), 12 - PORTRAIT_RANGE * cos(CHAPTER), EYE[2]),
     EYE, PORTRAIT_LENS, 0, -.67),
)


def route(finish='bow', portrait=False):
    """Interpolate the entire shot with one clamped C2 cubic spline."""
    marks = PORTRAIT if portrait else MARKS
    keys = np.array([(frame, *eye, *aim, *optics) for frame, eye, aim, *optics in marks])
    frames, data = keys[:, 0], keys[:, 1:]
    h = np.diff(frames)
    secant = np.diff(data, axis=0) / h[:, None]
    matrix = np.diag(2 * (np.r_[h, 0.] + np.r_[0., h])) + np.diag(h, 1) + np.diag(h, -1)
    rhs = np.vstack((.25 * secant[0], np.diff(secant, axis=0), -.93 * secant[-1]))
    bend = np.linalg.solve(matrix, 6 * rhs)
    result = []
    for frame in range(COUNT):
        k = max(0, int(np.searchsorted(frames, frame)) - 1)
        v = (frame - frames[k]) / h[k]
        u = 1 - v
        correction = ((u**3-u)*bend[k] + (v**3-v)*bend[k+1]) * h[k]**2 / 6
        result.append(u * data[k] + v * data[k+1] + correction)
    path = np.array(result)
    if finish == 'bow':
        # Bank gently into the diagonal of the approaching ship. The final
        # two seconds use a quintic optical push. Original marks give the
        # level 65-percent framing when the shot is used on its own.
        def ease(first):
            u = np.clip((np.arange(COUNT) - first) / (COUNT - 1 - first), 0., 1.)
            return u**3 * (10. + u * (-15. + 6. * u))
        # The portrait cut is steeper, from low left to high right.
        path[:, 7] += -29.05 * ease(324) if portrait else 13.5 * ease(364)
        push = 1. + (.85 / .65 - 1.) * ease(395)
        path[:, 6] = np.degrees(2 * np.arctan(np.tan(np.radians(path[:, 6]) / 2) / push))
    return path


def clearance(gallery, path):
    """Bound clearance over every chord between timed camera positions.

    Distance to a fixed closed set is 1-Lipschitz. Subtract half the longest
    interval between samples to get a conservative bound between samples too.
    The importer retains rigidly placed instances of the Greenware triangle
    meshes. Only the invisible collision helpers are excluded.
    """
    from mathutils.bvhtree import BVHTree

    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    obstacles, trees = [], {}
    triangles = 0
    for obj in gallery.all_objects:
        if obj.type != 'MESH' or obj.hide_render or not obj.data.polygons:
            continue
        transform = obj.matrix_world.copy()
        axes = np.array(transform.to_3x3())
        if not np.allclose(axes.T @ axes, np.eye(3), atol=1.e-5):
            raise ValueError('Expected rigid gallery placements')
        if obj.data not in trees:
            trees[obj.data] = BVHTree.FromObject(obj, graph)
        corners = np.array([transform @ Vector(x) for x in obj.bound_box])
        triangles += len(obj.data.polygons)
        obstacles.append((obj.name, transform.inverted(), trees[obj.data],
                          corners.min(axis=0), corners.max(axis=0)))
    if not obstacles:
        raise ValueError('Expected a visible Greenware gallery')
    lo = np.array([x[-2] for x in obstacles])
    hi = np.array([x[-1] for x in obstacles])
    positions = path[:, :3]
    measured = []
    for tick in range(4 * (len(positions) - 1) + 1):
        f, sub = divmod(tick, 4)
        point = positions[f] if not sub else positions[f] * (1 - sub/4) + positions[f+1] * (sub/4)
        bound = np.linalg.norm(np.maximum(np.maximum(lo - point, point - hi), 0.), axis=1)
        best, label = 1000., ''
        for i in np.argsort(bound):
            if bound[i] > best:
                break
            name, local, tree, *_ = obstacles[i]
            *_, d = tree.find_nearest(local @ Vector(point), best)
            if d is not None and d < best:
                best, label = d, name
        measured.append((float(best), tick / 4, label))
    sample, at, nearest = min(measured)
    step = np.linalg.norm(np.diff(positions, axis=0), axis=1).max()
    water = positions[:, 2].min() + 3.5
    evidence = dict(objects=len(obstacles), faces=triangles, camera_samples=len(measured),
                    nearest=nearest, nearest_frame=at, sampled_clearance_m=sample,
                    continuous_clearance_m=sample - step/8, clearance_to_mean_water_m=water)
    print('Camera clearance', json.dumps(evidence), flush=True)
    if min(water, sample - step/8) < .65:
        raise ValueError('The drone is too close to the scene')
    return evidence


def item(label, data, location, focus=(0., 0., 0.)):
    obj = bpy.data.objects.new(label, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = Vector(location)
    obj.rotation_euler = (Vector(focus) - obj.location).to_track_quat('-Z', 'Y').to_euler()
    return obj


def estuary(hdr):
    """An irregular band of deep-water gravity waves under moving capillaries.

    The horizontal grid is dense near the south approach and rapidly widens
    offshore. Swell speed follows the deep-water dispersion relation. The
    animated noise in the normal covers only the finest scales.
    """
    count = 353
    q = np.linspace(-1., 1., count, dtype=np.float32)
    x, y = np.meshgrid(92 * q + 1024 * q**11, 92 * q + 1024 * q**11 - 35)
    x, y = x.ravel(), y.ravel()
    vertices = np.column_stack((x, y, np.full_like(x, -3.5)))
    corners = np.arange(count**2).reshape(count, count)[:-1, :-1].ravel()
    faces = corners[:, None] + np.array([0, 1, count + 1, count])
    mesh = bpy.data.meshes.new('Tidal surface')
    mesh.from_pydata(vertices.tolist(), [], faces.tolist())
    mesh.polygons.foreach_set('use_smooth', np.ones(len(faces), dtype=bool))
    mesh.update()
    sea = bpy.data.objects.new('Tidal water', mesh)
    bpy.context.scene.collection.objects.link(sea)

    rng = np.random.default_rng(6271)
    phase, omega, depth = [], [], []
    for i, wavelength in enumerate(np.geomspace(3.12, 21., 36)):
        k = 2 * np.pi / wavelength
        direction = rng.normal(2.61 if i % 4 else -.55, .61)
        phase.append(k * (cos(direction) * x + sin(direction) * y) + rng.uniform(0., 2*np.pi))
        omega.append(np.sqrt(9.81 * k))
        depth.append(.016 * (wavelength / 9.)**.65 * rng.uniform(.63, 1.17))
    a = np.array(phase, dtype=np.float32)
    amp = np.array(depth, dtype=np.float32)[:, None]
    sine = amp * np.sin(a)
    cosine = amp * np.cos(a)
    frequency = np.array(omega, dtype=np.float32)
    print('Maximum swell rise (metres)', float(amp.sum()), flush=True)

    # The plinth meets the water on a chamfered outline. West and east
    # pier shoulders project from the wall below their mooring posts.
    edge = np.maximum(np.maximum(abs(x) - 24.31, abs(y) - 42.81),
                      .707107 * (abs(x) + abs(y) - 61.62))
    anchor = np.clip(np.rint(y / 6.79), -5, 5) * 6.79
    edge = np.maximum(0., np.minimum(edge, np.maximum(abs(x)-24.741, abs(y-anchor)-.805)))
    shelf = np.clip(.77 * np.exp(-.063 * edge) + .13*np.cos(.122*x+.167*y)
                    + .08*np.sin(.337*x-.213*y), 0., 1.)
    blue = np.array((.0018, .014, .034), dtype=np.float32)
    shoal = np.array((.0035, .076, .095), dtype=np.float32)
    colour = blue + shelf[:, None] * (shoal-blue)
    rgba = np.ones((len(x), 4), dtype=np.float32)
    tint = mesh.color_attributes.new(name='Depth', type='FLOAT_COLOR', domain='POINT')

    water = bpy.data.materials.new('Blue water')
    if not water.node_tree:
        water.use_nodes = True
    mesh.materials.append(water)
    tree = water.node_tree
    shader = tree.nodes['Principled BSDF']
    shader.inputs['Roughness'].default_value = .078
    shader.inputs['IOR'].default_value = 1.333
    pigment = tree.nodes.new('ShaderNodeVertexColor')
    pigment.layer_name = tint.name
    # Direct sun gives the shadows of the stone rails a hard boundary.
    # Fill from light scattered in the water column beneath the waves.
    filtered = tree.nodes.new('ShaderNodeVectorMath')
    filtered.operation = 'SCALE'
    filtered.inputs['Scale'].default_value = .46
    tree.links.new(pigment.outputs['Color'], filtered.inputs[0])
    tree.links.new(filtered.outputs[0], shader.inputs['Base Color'])
    tree.links.new(pigment.outputs['Color'], shader.inputs['Emission Color'])
    shader.inputs['Emission Strength'].default_value = 3.98
    water.cycles.emission_sampling = 'NONE'
    coords = tree.nodes.new('ShaderNodeNewGeometry')
    # Sea mist merges the remote surface with the world radiance along
    # the same sightline. Only the view through the air receives this term.
    ray = tree.nodes.new('ShaderNodeLightPath')
    air = tree.nodes.new('ShaderNodeMapRange')
    air.interpolation_type = 'SMOOTHERSTEP'
    air.inputs['From Min'].default_value = 22.
    air.inputs['From Max'].default_value = 258.
    tree.links.new(ray.outputs['Ray Length'], air.inputs['Value'])
    weight = tree.nodes.new('ShaderNodeMath')
    weight.operation = 'MULTIPLY'
    tree.links.new(ray.outputs['Is Camera Ray'], weight.inputs[0])
    tree.links.new(air.outputs[0], weight.inputs[1])
    look = tree.nodes.new('ShaderNodeVectorMath')
    look.operation = 'SCALE'
    look.inputs['Scale'].default_value = -1.
    tree.links.new(coords.outputs['Incoming'], look.inputs[0])
    sky = tree.nodes.new('ShaderNodeTexEnvironment')
    sky.image = bpy.data.images.load(str(hdr.resolve()), check_existing=True)
    tree.links.new(look.outputs[0], sky.inputs['Vector'])
    haze = tree.nodes.new('ShaderNodeEmission')
    haze.inputs['Strength'].default_value = 5.72
    tree.links.new(sky.outputs['Color'], haze.inputs['Color'])
    mix = tree.nodes.new('ShaderNodeMixShader')
    tree.links.new(weight.outputs[0], mix.inputs[0])
    tree.links.new(shader.outputs[0], mix.inputs[1])
    tree.links.new(haze.outputs[0], mix.inputs[2])
    tree.links.new(mix.outputs[0], tree.nodes['Material Output'].inputs['Surface'])

    last, foam = None, []
    for scale, depth, speed in ((1.32, .064, .5), (4.34, .0091, .97)):
        wave = tree.nodes.new('ShaderNodeTexNoise')
        wave.noise_dimensions = '4D'
        wave.inputs['Scale'].default_value = scale
        wave.inputs['Detail'].default_value = 2.14
        wave.inputs['Roughness'].default_value = .49
        tree.links.new(coords.outputs['Position'], wave.inputs['Vector'])
        bump = tree.nodes.new('ShaderNodeBump')
        bump.inputs['Strength'].default_value = .73
        bump.inputs['Distance'].default_value = depth
        tree.links.new(wave.outputs['Fac'], bump.inputs['Height'])
        if last is not None:
            tree.links.new(last, bump.inputs['Normal'])
        last = bump.outputs['Normal']
        foam.append((wave.inputs['W'], speed))
    tree.links.new(last, shader.inputs['Normal'])

    def flow(t):
        k = frequency * t
        elevation = np.cos(k) @ sine - np.sin(k) @ cosine
        vertices[:, 2] = elevation - 3.5
        mesh.vertices.foreach_set('co', vertices.ravel())
        swash = np.exp(-3.89 * edge) * np.clip(.63 + 4.63*elevation, 0., 1.)
        rgba[:, :3] = colour + swash[:, None] * np.array([.19, .22, .215], dtype=np.float32)
        tint.data.foreach_set('color', rgba.ravel())
        mesh.update()
        for value, rate in foam:
            value.default_value = rate * t
    return flow


def lighting(scene, hdr):
    """Light from the same estuary as the interactive observatory."""
    if not scene.world.node_tree:
        scene.world.use_nodes = True
    world = scene.world.node_tree
    sky = world.nodes.new('ShaderNodeTexEnvironment')
    sky.image = bpy.data.images.load(str(hdr.resolve()))
    sky.projection = 'EQUIRECTANGULAR'
    world.links.new(sky.outputs['Color'], world.nodes['Background'].inputs['Color'])
    ray = world.nodes.new('ShaderNodeLightPath')
    power = world.nodes.new('ShaderNodeMath')
    power.operation = 'MULTIPLY_ADD'
    power.inputs[1].default_value = 3.48
    power.inputs[2].default_value = 2.24
    world.links.new(ray.outputs['Is Camera Ray'], power.inputs[0])
    world.links.new(power.outputs[0], world.nodes['Background'].inputs['Strength'])

    def area(loc, focus, w, h, watts, tint, spread=180.):
        lamp = bpy.data.lights.new('Window bounce', 'AREA')
        lamp.energy = watts
        lamp.color = tint
        lamp.shape = 'RECTANGLE'
        lamp.size, lamp.size_y = w, h
        lamp.spread = radians(spread)
        item('Window bounce', lamp, loc, focus)

    sun = bpy.data.lights.new('Afternoon', 'SUN')
    sun.energy = 84
    sun.angle = radians(.84)
    sun.color = (1., .785, .535)
    item('Sun', sun, (50., -16., 26.05))
    for side in (-1, 1):
        for y in (-17.5, -10.5, -3.5, 3.5, 10.5, 17.5):
            area((side*13.95, y, 9.35), (0., y-1., 4.), 3.6, 3.5,
                 95 if side > 0 else 52, (1., .78, .55) if side > 0 else (.52, .7, 1.))
    area((0., 20.6, 10.9), (0., 11., 6.3), 7., 6., 820, (1., .75, .4))
    area((0., -20.75, 8.), (0., 0., 3.), 7., 8., 434, (.68, .79, 1.))
    area((-6., 5.1, 10.), EYE, 1., 5., 265, (1., .72, .38))
    area((-7.5, 18.5, 11.4), EYE, 4., 4.7, 744, (.29, .56, 1.))
    area((5.63, 6.47, 13.19), EYE, 1.65, 3.2, 358, (1., .7, .36))

    # Two fixed strip lights appear in the brass as the eye crosses the
    # axis of the ecliptic. Flag the cool beam above the polished floor,
    # leaving an edge reflection on the enamel at the end of the flight.
    area((-4.63, 17.33, 7.78), EYE, 3.45, .85, 370, (.113, .45, 1.), 50.)
    area((3.91, 7.13, 8.34), EYE, .63, 4.2, 942, (1., .89, .67))

    # Bounded participating air scatters the sun through the actual openings.
    bpy.ops.mesh.primitive_cube_add(size=2., location=(0., 0., 11.75))
    air = bpy.context.object
    air.name = 'Mist in the nave'
    air.scale = (14.1, 21.1, 11.9)
    material = bpy.data.materials.new('Sea haze')
    if not material.node_tree:
        material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    scatter = tree.nodes.new('ShaderNodeVolumeScatter')
    scatter.inputs['Density'].default_value = .0038
    scatter.inputs['Anisotropy'].default_value = .3
    scatter.inputs['Color'].default_value = (.87, .83, .75, 1.)
    out = tree.nodes.new('ShaderNodeOutputMaterial')
    tree.links.new(scatter.outputs[0], out.inputs['Volume'])
    air.data.materials.append(material)


def camera_path(scene, path):
    camera = bpy.data.cameras.new('Observatory drone')
    camera.clip_start = .025
    camera.clip_end = 3200.
    camera.sensor_fit = 'VERTICAL'
    camera.sensor_height = 20.25
    drone = item(camera.name, camera, (0., -1., 1.))
    scene.camera = drone
    scene.render.fps = FPS
    scene.frame_start = 0
    scene.frame_end = COUNT - 1
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = .145
    drone.rotation_mode = 'QUATERNION'
    previous = None
    # Sample the spline once per frame. Linear subframes retain the exact
    # chords checked for clearance and let Cycles integrate the shutter.
    bpy.context.preferences.edit.keyframe_new_interpolation_type = 'LINEAR'
    for frame, row in enumerate(path):
        eye, focus = Vector(row[:3]), Vector(row[3:6])
        angle = (focus - eye).to_track_quat('-Z', 'Y')
        angle = angle @ Quaternion((0., 0., 1.), radians(row[7]))
        if previous is not None and angle.dot(previous) < 0.:
            angle.negate()
        previous = angle.copy()
        drone.location = eye
        drone.rotation_quaternion = angle
        camera.lens = camera.sensor_height / (2 * tan(radians(row[6]) / 2))
        drone.keyframe_insert('location', frame=frame)
        drone.keyframe_insert('rotation_quaternion', frame=frame)
        camera.keyframe_insert('lens', frame=frame)
    return drone


def render(scene, path, args, frames):
    scene.render.engine = 'CYCLES'
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = args.width
    scene.render.resolution_y = round(args.width * (16/9 if args.portrait else 9/16))
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.compression = 0  # retain full PNGs for the edit
    scene.render.use_persistent_data = True
    scene.cycles.samples = args.samples
    scene.render.filter_size = .98
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 7
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.volume_bounces = 1
    scene.cycles.sample_clamp_indirect = 6.
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = .011
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - High Contrast'
    prefs = bpy.context.preferences.addons['cycles'].preferences
    try:
        prefs.compute_device_type = 'OPTIX'
        prefs.get_devices()
        if any(d.type == 'OPTIX' for d in prefs.devices):
            for d in prefs.devices:
                d.use = d.type == 'OPTIX'
            scene.cycles.device = 'GPU'
    except TypeError:
        pass
    print('Cycles device', scene.cycles.device, flush=True)
    lighting(scene, args.sky)
    flow = estuary(args.sky)
    camera = camera_path(scene, path)
    for frame in frames:
        scene.frame_set(frame)
        if (camera.location - Vector(path[frame, :3])).length > .0001:
            raise ValueError('Camera curve changed after clearance check')
        scene.view_settings.exposure = path[frame, 8]
        flow(frame / FPS)
        scene.render.filepath = str(args.out / f'{frame:04d}.png')
        print('Rendering frame', frame, flush=True)
        bpy.ops.render.render(write_still=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--sky', type=Path)
    parser.add_argument('--finish', choices=('bow', 'ring'), default='bow')
    parser.add_argument('--portrait', action='store_true',
                        help='Fly the upright 9:16 shot with its own camera and lens')
    parser.add_argument('--width', type=int, help='Output width, default 1920 or 1080 for portrait')
    parser.add_argument('--samples', type=int, default=48)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--frames', nargs='+', type=int)
    mode.add_argument('--span', nargs=2, type=int, metavar=('FIRST', 'LAST'))
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    if args.width is None:
        args.width = 1080 if args.portrait else 1920
    if args.width < 32 or args.samples < 1:
        raise ValueError('Expected an image width of at least 32 pixels and one or more samples')
    if not bpy.app.background or bpy.data.filepath:
        raise ValueError('Use a factory Blender background process')
    if not args.check and (not args.sky or not args.sky.is_file()):
        raise ValueError('Provide the matching equirectangular sky')
    frames = range(args.span[0], args.span[1] + 1) if args.span else args.frames
    if not args.check and (not frames or min(frames) < 0 or max(frames) >= COUNT):
        raise ValueError(f'Choose frames from 0 through {COUNT - 1}')
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    gallery = import_bundle(str(args.bundle.resolve()), geometry_only=args.check)
    path = route(args.finish, args.portrait)
    result = clearance(gallery, path)
    # Angle of the projected ecliptic's long axis at the face-on finish.
    tilt, slant = radians(23.44), radians(30.)
    grade = (sin(tilt) * cos(CHAPTER) + tan(slant) * sin(CHAPTER)) / cos(tilt)
    overlay = degrees(atan(grade)) - path[-1, 7]
    depth = PORTRAIT_RANGE if args.portrait else RANGE
    height = RIM / (depth * tan(radians(path[-1, 6]) / 2))
    result.update(fps=FPS, count=COUNT, chapter_height=height, ecliptic_degrees=overlay,
                  chapter_width=height * (16/9 if args.portrait else 9/16),
                  aspect='9:16' if args.portrait else '16:9',
                  finish=args.finish, camera=path.tolist())
    (args.out / 'path.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    if not args.check:
        render(scene, path, args, frames)


if __name__ == '__main__':
    import bpy
    from mathutils import Quaternion, Vector

    sys.path[:0] = [str(ROOT / 'importers' / name) for name in ('shared', 'greenware-blender')]
    from greenware_blender.importer import import_bundle

    main()
