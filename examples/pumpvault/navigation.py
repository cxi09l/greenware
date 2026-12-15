"""Print a checked survey of the walkways, water, lamps and grating openings."""
from math import hypot

from survey import ARCHES, BAYS, CROSSINGS, LANTERNS, OVERFLOWS, SIDES, SPILLWAYS, STAGE, TIDE


FRAMES = {
    "rear": ((-1.737, 6.81, 1.211), (0., 3.27, 1.281), 48),
    "front": ((1.371, -6.721, 1.586), (0., -1.57, 1.263), 48),
    "portrait": ((.541, -3.531, 1.778), (0., -1.57, 1.731), 32),
    "arrival": ((2.34, -18.98, 1.72), (-.71, -.13, 3.68), 61),
    "nave": ((0., -17.46, 1.78), (0., 18., 4.19), 57),
    "arches": ((-2.73, -11.24, 1.56), (2.88, 2.34, 5.47), 64),
    "shaft": ((-1.46, -4.48, 1.72), (.09, 0., 6.78), 67),
    "gantry": ((8.515, -15.81, 2.71), (-2., 2.6, 2.92), 63),
    "drain": ((-3.2, -8.78, .96), (-6.28, -5.94, .55), 56),
    "pump": ((-2.76, 4.91, 1.97), (-8.32, 6.04, 2.49), 49),
    "bridge": ((-1.33, 10.93, 1.81), (7.33, 12.38, 2.92), 55),
    "north": ((2.85, 13.62, 1.66), (-.17, 20.61, 3.39), 54),
    "lamp": ((2.62, -4.72, 2.32), (3.614, -3., 2.99), 45),
}


def walk():
    blocks, floors, water, stairs = [], [], [], []
    floors.append([-3.98, -21, 3.98, 21, 0])
    for d in SIDES:
        def rect(lo, hi, y0, y1):
            return [lo if d == 1 else -hi, y0, hi if d == 1 else -lo, y1]

        floors.append([*rect(7.37, 10.38, -21, 21), STAGE])
        water.append([*rect(3.96, 7.56, -21, 21), TIDE])
        for y in ARCHES:
            blocks.append(rect(3.85, 5.17, y-.645, y+.645))
            blocks.append(rect(9.59, 10.58, y-.48, y+.48))
        for y in BAYS:
            if y in CROSSINGS:
                floors.append([*rect(3.88, 4.59, y-1.52, y+1.52), 0])
                floors.append([*rect(6.84, 7.55, y-1.52, y+1.52), STAGE])
                stairs.append(dict(foot=[4.59*d, y], head=[6.84*d, y], width=3.04,
                                   z0=0, z1=STAGE, steps=6))
                for offset in (-1.49, 1.49):
                    blocks.append(rect(3.89, 7.58, y+offset-.06, y+offset+.06))
                spans = [(y-3, y-1.48), (y+1.48, y+3)]
            else:
                spans = [(y-3, y+3)]
                blocks.append(rect(9.046, 10.58, y-1.65, y+1.65))
            for start, end in spans:
                blocks.append(rect(3.848, 4.129, start, end))
                blocks.append(rect(7.26, 7.559, start, end))
    return dict(
        ocean=TIDE, spawn=[0., -17.46, 0.], facing=[0., 1.],
        units="metre", vertical="+Z",
        track=dict(start=[0., 3.27, 0.], end=[0., -1.57, 0.], facing=[0., -1.]),
        # Conservative empty boxes for camera movement, [min, max].
        corridors=[
            [[-3.31, -19.57, .065], [3.31, 19.57, 3.83]],
            [[-2.17, -19.57, .065], [2.17, 19.57, 6.46]],
            [[7.611, -19.57, 1.043], [8.966, 19.57, 3.26]],
            [[-8.966, -19.57, 1.043], [-7.611, 19.57, 3.26]],
            *[[[-8.966, y-1.23, 1.04], [8.966, y+1.23, 3.197]] for y in CROSSINGS],
        ],
        boundary=[10.38, 19.62, 30.], floors=floors, blocks=blocks,
        stairs=stairs, disks=[], frames=FRAMES, water=water,
        falls=[dict(top=[6.962*d, y, 2.033], bottom=[6.315*d, y, TIDE],
                    width=.797, depth=.254) for d, y in SPILLWAYS],
        curtains=[dict(top=[5.574*d, y, 3.284], bottom=[5.116*d, y, TIDE],
                       width=2.68, depth=.184) for d, y in OVERFLOWS],
        shafts=[dict(top=[0., y, 8.644], bottom=[-1.92, y+1.26, -.02],
                     width=2.82, depth=3.12) for y in CROSSINGS],
        lamps=LANTERNS,
    )


def elevation(survey, x, y, radius):
    a, b, c = survey["boundary"]
    if abs(x) > a-radius or abs(y) > b-radius or abs(x)+abs(y) > c-1.415*radius:
        return None
    for x0, y0, x1, y1 in survey["blocks"]:
        if hypot(max(x0-x, x-x1, 0), max(y0-y, y-y1, 0)) < radius:
            return None
    for stair in survey["stairs"]:
        x0, y0 = stair["foot"]
        t = (x-x0)/(stair["head"][0]-x0)
        if 0 <= t <= 1 and abs(y-y0) <= stair["width"]/2:
            return stair["z1"]*t
    for x0, y0, x1, y1, z in reversed(survey["floors"]):
        if x0 <= x <= x1 and y0 <= y <= y1:
            return z
    return None


def check(data):
    assert abs(data["track"]["start"][1] - data["track"]["end"][1] - 4.84) < 1.e-8
    for i in range(49):
        assert elevation(data, 0, 3.27 - 4.84*i/48, .43) == 0
    for d in SIDES:
        for route in ([(3.3*d, -19), (3.3*d, 19)],
                      [(0, -18), (0, -12), (8.34*d, -12), (8.34*d, 12), (0, 12), (0, 0), (8.34*d, 0)]):
            last = None
            for (x, y), (a, b) in zip(route, route[1:]):
                count = int(1+hypot(a-x, b-y)/.05)
                for i in range(count+1):
                    h = elevation(data, x+(a-x)*i/count, y+(b-y)*i/count, .35)
                    assert h is not None and (last is None or abs(last-h) < .026)
                    last = h
        for y in (-18, -6, 6, 18):
            assert elevation(data, d*5.7, y, .287) is None


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Write JSON here instead of printing it.")
    args = parser.parse_args()
    data = walk()
    check(data)
    body = json.dumps(data, separators=(",", ":"))
    if args.out is None:
        print(body)
    else:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(body+"\n", encoding="utf-8")
