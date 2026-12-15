"""Compact survey for a ground controller. Print JSON to stage alongside the scene.

Coordinates in metres, +Z up. Blocks and floors are [minX,minY,maxX,maxY].
Floors add a fifth field for Z. A stair supersedes a floor in its span and
runs from foot towards head, measured from centre to centre across its width.
"""
from math import hypot
from survey import AXES, PORCH, TOWERS, TREADS, furniture

FRAMES = {
    # Eye, aim, vertical field of view in degrees.
    "arrival": ((0, -40, -.66), (0, -24, 6.76), 62),
    "nave": ((0, -15.52, 1.88), (0, 9.76, 6.22), 56),
    "hero": ((0, -17.8, 1.63), (0, 11.5, 6.7), 51),
    "threshold": ((0, -19.95, 2.471), (0, 9.6, 6.93), 62),
    "apron": ((1.478, -17.684, 1.736), (-3.011, -.53, 4.48), 58),
    "clock": ((-3.2, .16, 1.89), (.26, 12.46, 7.8), 57),
    "balcony": ((3.85, 16.41, 4.59), (-1.08, -1.38, 4.68), 57),
    "vault": ((-2.6, -8.3, 4.69), (.52, 5.7, 17.66), 64),
    "painting": ((-9.76, -10.72, 2.35), (-13.8, -10.5, 4.56), 58),
    "aisle": ((-11.58, -18.3, 1.81), (-11.3, 6.84, 4.88), 59),
    "lion": ((-3.245, -10.795, 1.84), (-6.0, -6.84, 2.82), 46),
    "griffin": ((1.78, 3.29, 2.28), (6., 8.5, 4.59), 47),
    "quay": ((22.75, -36.81, .11), (7.1, -20.91, 8.31), 54),
    "south": ((-37.9, -66.8, 19.4), (.56, -6.5, 8.11), 45),
    "windows": ((46.5, -25.64, 10.9), (9.8, .0, 8.61), 47),
    "rose": ((-4.72, 57.6, 15.64), (.31, 20.64, 11.38), 43),
    "aerial": ((56.7, -68.4, 52.1), (.0, -.62, 7.04), 43),
    "copper": ((33.7, 42.1, 39.42), (-.89, 9.54, 15.7), 49),
    "quayside": ((8.066, -40.09, -.714), (13.55, -36.75, -.871), 47),
    "bell": ((18.42, -31.97, 13.91), (13.43, -24.17, 14.995), 36),
    "dial": ((4.748, 14.39, 7.01), (1.105, 12.42, 3.81), 59),
    "orbit": ((-6.781, 13.488, 8.837), (.146, 11.502, 7.644), 63),
    "medallion": ((.79, 6.718, 2.608), (-.139, 9., 2.591), 42),
}


def walk():
    blocks = []
    def box(x, y, w, d):
        blocks.append([round(x-w/2, 4), round(y-d/2, 4),
                       round(x+w/2, 4), round(y+d/2, 4)])

    flights = []
    def step(x, y, u, v, width, low, high, count):
        flights.append(dict(foot=[x,y], head=[u,v], width=width,
                            z0=low, z1=high, steps=count))

    for side in (-1, 1):
        # The upper terrace has two ceremonial stairs and two shorter side stairs.
        step(0, side*36.45, 0, side*29.25, 15.04, -2.4, 0, 15)
        step(side*22.57, 0, side*19.50, 0, 5.72, -2.4, 0, 13)
        box(side*14.614, 0., 2.00, 42.00)
        for y in AXES:
            box(side*14.96, y, 3.37, 2.014)
        for y in TREADS:
            box(side*9, y, 2.036, 2.036)
        for hand in (-1, 1):
            box(hand*TOWERS[0], side*TOWERS[1], 7.79, 7.79)
            box(hand*8.918, side*24.89, 1.64, 1.64)
            box(hand*7.874, side*32.841, .921, 8.014)
            box(hand*21.045, side*3.116, 3.927, .614)
            box(hand*13.622, side*29.224, 11.22, .23)
            box(hand*19.417, side*16.21, .586, 25.9)
            # The four corners of the upper terrace have 1.75 m chamfers.
            # Return the boundaries inward before the two grades meet.
            box(hand*18.647, side*29.0, 1.746, .536)
            box(hand*18.957, side*28.666, 1.126, 1.204)
        box(side*6, -6.25, 3.683, 4.96)
        box(side*6, 8.5, 4.11, 4.11)
        box(side*8.982, -21.504, 11.78, 1.698)
        box(side*8.785, 21.5, 12.198, 1.71)
        box(side*3.039, -19.30, .664, 3.83)
        box(side*2.618, 19.5, .664, 3.41)
        box(side*5.4555, 24.306, .954, 4.442)
        box(side*4.231, 22.492, 2.76, .366)
    for x in PORCH:
        box(x, -26.531, 2.211, 2.211)
    lamps = []
    for kind, key, (x,y,z), turn in furniture():
        if kind == "mooring":
            box(x, y, 2.376, 2.376)
        else:
            box(x, y, 1.39, 3.312)
            hand = 1 if turn > 0 else -1
            lx, ly = x+.044*hand, y+2.291*hand
            box(lx, ly, .922, .922)
            lamps.append([round(lx, 3),round(ly, 3),round(z+3.25, 3)])
    # Stair edges exposed to a lower grade have a shoulder in the collision plan.
    step(0, 2.4, 0, 6, 28., 0, 1.4, 8)
    step(0, 26.05, 0, 22.562, 10.35, 0, 1.4, 8)
    return dict(
        ocean=-3.5, spawn=[0., -14.32, 0.], facing=[0., 1.],
        boundary=[23.83, 42.282, 60.65],
        floors=[[-24.5,-43.,24.5,43.,-2.4], [-19.5,-29.25,19.5,29.25,0.],
                [-14.,6.,14.,21.12,1.4], [-5.73,21.12,5.73,22.57,1.4]],
        blocks=blocks, disks=[[0,12,3.54]], stairs=flights, lamps=lamps, frames=FRAMES,
    )


def sample(data, x, y, radius=.287):
    """Test the authored footprints. Smooth the step heights for a walking camera."""
    a, b, c = data["boundary"]
    if abs(x)>a-radius or abs(y)>b-radius or abs(x)+abs(y)>c-1.415*radius:
        return None
    for left, bottom, right, top in data["blocks"]:
        if hypot(max(left-x, x-right, 0), max(bottom-y, y-top, 0)) < radius:
            return None
    if any(hypot(x-dx, y-dy) < r+radius for dx,dy,r in data["disks"]):
        return None
    for stair in data["stairs"]:
        u, v = stair["foot"]
        w, h = stair["head"][0]-u, stair["head"][1]-v
        length = hypot(w,h)
        t = ((x-u)*w+(y-v)*h)/(length*length)
        if 0<=t<=1 and abs((x-u)*h-(y-v)*w) <= .5*stair["width"]*length:
            return stair["z0"]+(stair["z1"]-stair["z0"])*t
    for x0, y0, x1, y1, z in reversed(data["floors"]):
        if x0<=x<=x1 and y0<=y<=y1:
            return z
    return None


def check(data):
    """Sweep the centre route past the clock and out on the other side."""
    paths = [
        [(0,-41), (0,5), (-3.38,6.33), (-3.62,10.61), (-3.73,10.861), (-4.268,11.27), (-4.31,14.66), (0,17), (0,40.4)],
        [(23.326, -34.), (23.326, 0.), (18., 0.), (18., 19.)],
        [(-23.326, 34.), (-23.326, 0.), (-18., 0.), (-18., -19.)],
        [(0,-10.55), (-11.246,-10.55), (-11.246, 18.)],
    ]
    for path in paths:
        last = None
        for (x0,y0),(x1,y1) in zip(path, path[1:]):
            n = int(1+hypot(x1-x0,y1-y0)/.05)
            for j in range(n+1):
                x = x0+(x1-x0)*(j/n)
                y = y0+(y1-y0)*(j/n)
                z = sample(data,x,y)
                assert z is not None, ("blocked walk", x,y)
                assert last is None or abs(last-z)<.061, ("unexpected drop", x,y,z,last)
                last = z
    for sx in (-1,1):
        for sy in (-1,1):
            for i in range(41):
                x = 17.5 + i*.05
                # A 287 mm radius needs at least 406 mm of clearance
                # measured along the coordinate sum at the cut corner.
                assert sample(data, sx*x, sy*(46.601-x)) is None


if __name__=="__main__":
    import audit  # Local CPU-only test guard
    import json
    data = walk()
    check(data)
    print(json.dumps(data, separators=(",",":")))
