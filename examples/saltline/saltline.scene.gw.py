"""Saltline: a hillside town and the harbour below its high street.

Every asset is a program beside this one; `layout.py` says where each stands.
The sea, the sky and the far ridges are drawn by the site, not built here.
"""
from greenware import Scene

from layout import placements


def build(p):
    scene = Scene("saltline")
    scene.environment(sky=(.3, .55, .95), sun=(.738, -.365, 1.), sun_color=(1., .85, .645), sun_strength=1.3,
                      fog=(.246, .539, 1.), fog_distance=2500.)
    programs = {}
    for program, key, at, turn, params in placements():
        if program not in programs:
            programs[program] = scene.asset(program+".gw.py")
        scene.place(programs[program], key=key, at=at, turn=turn, params=params or None)
    scene.targets(triangles=1_700_000, warn="triangles")
    return scene
