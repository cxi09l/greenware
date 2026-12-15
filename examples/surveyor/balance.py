"""A human armature, two authored takes and a repeatable planted-foot constraint."""
from math import cos, pi, sin

import numpy as np

from greenware import geom
from greenware.motion import Skeleton, rotate, swing, two_bone

SIDES = {"right": -1, "left": 1}
X, Y, Z = np.eye(3)
PERIOD, STANCE = 1.15, .55  # seconds, fraction of a stride
HEIGHT = 1.74
BADGE = (51, -146, 1342)


def register(asset, scale):
    """Design dimensions are millimetres. The motion solver works entirely in metres."""
    pivot, parents, frames, refs = {}, {}, {None: np.eye(4)}, {None: None}

    def bone(name, parent, start, end):
        p, q = scale*start, scale*end
        frame = frames[parent]
        local = frame[:3, :3].T @ (p-frame[:3, 3])
        direction = geom.bone_toward(frame, q-p)
        refs[name] = asset.bone(name, on=refs[parent], at=local, toward=direction,
                                length=np.linalg.norm(q-p), role=None if name in ("travel", "badge") else name)
        frames[name] = geom.bone_world_frame(frame, at=local, toward=direction)
        pivot[name], parents[name] = p, parent

    bone("travel", None, (0, 0, 0), (0, 0, 50))
    bone("hips", "travel", (0, 0, 891), (0, 0, 1030))
    bone("spine", "hips", (0, 0, 1030), (0, 4, 1210))
    bone("chest", "spine", (0, 4, 1210), (0, 0, 1458))
    bone("badge", "chest", BADGE, BADGE-Z*78)
    bone("neck", "chest", (0, 0, 1458), (0, -18, 1550))
    bone("head", "neck", (0, -18, 1550), (0, -18, 1740))
    for side, d in SIDES.items():
        def chain(parent, names, marks):
            for name, a, b in zip(names, marks, marks[1:]):
                key = side+"_"+name
                bone(key, parent, a, b)
                parent = key
        chain("chest", ["shoulder", "upper_arm", "lower_arm", "hand"],
              [(46*d, 0, 1426), (177*d, 1, 1390), (265*d, 13, 1127),
               (302*d, -76, 888), (301*d, -94, 788)])
        chain("hips", ["upper_leg", "lower_leg", "foot", "toes"],
              [(90*d, 0, 891), (102*d, -47, 492), (111*d, 0, 103),
               (122*d, -134, 43), (128*d, -197, 31)])
    rig = Skeleton(tuple(pivot), tuple(parents.values()), list(pivot.values()))
    return refs["travel"], rig, pivot


def curve(u):
    t = np.clip(u, 0., 1.)
    return t*t*(3-2*t)


def walk(joints, u, scale, stride):
    # One full stride per clock. A planted boot travels opposite the game
    # root at a constant speed. Its mate swings past on a higher arc.
    angle = 2*pi*u
    lift = scale * (17*sin(angle), 0, -28-17*cos(2*angle))
    legs = {}
    for side, d in SIDES.items():
        cycle = (u + (.5 if d < 0 else 0)) % 1
        air = max(0., (cycle-STANCE)/(1-STANCE))
        drift = stride * (cycle - STANCE/2 - curve(air))
        hip, knee, foot = (joints[side+"_"+key] for key in ("upper_leg", "lower_leg", "foot"))
        aim = foot + Y*drift + Z*(scale[2]*102*sin(pi*air)**2)
        reach = np.linalg.norm(hip-knee)+np.linalg.norm(knee-foot)-.004
        # Limit the common pelvis height by both legs' reach before solving either.
        cap = np.sqrt(reach**2 - np.sum((aim-hip-lift)[:2]**2))
        ceiling = aim[2]+cap-hip[2]
        # A smooth minimum avoids a jolt where the limiting leg changes.
        lift[2] = -.007*np.logaddexp(-lift[2]/.007, -ceiling/.007)
        legs[side] = hip, knee, foot, aim

    twists = {"spine": rotate(X, 4) @ rotate(Z, 4*cos(angle)),
              "chest": rotate(Z, 3*cos(angle)), "neck": rotate(Z, -6*cos(angle))}
    for side, d in SIDES.items():
        h, k, a, target = legs[side]
        solution = two_bone(h, k, a, target=target-lift, pole=k-Y)
        assert not solution.fallback and solution.error_m < 1.e-6
        twists[side+"_upper_leg"] = solution.upper
        twists[side+"_lower_leg"] = solution.lower
        twists[side+"_foot"] = (solution.upper @ solution.lower).T  # sole stays level
        twists[side+"_upper_arm"] = rotate(X, 6+18*d*cos(angle-.24))
        twists[side+"_lower_arm"] = rotate(X, -6+5*d*cos(angle-.51))
    return twists, lift


def signal(joints, u):
    """Raise the right hand palm out, wave twice and ease back to rest."""
    a = curve(u/.31)*curve((1-u)/.31)
    sweep = 14*sin(8*pi*u)*a
    # Turn the upper arm out along its actual axis, then flex the elbow.
    arm = joints["right_lower_arm"]-joints["right_upper_arm"]
    turns = {"chest": rotate(Z, -7*a), "head": rotate(Z, -8*a),
             "right_shoulder": rotate(Y, 14*a), "right_upper_arm": rotate(Y, 56*a) @ rotate(arm, 76*a),
             "right_lower_arm": rotate(X, -65*a-sweep), "right_hand": rotate(X, -sweep)}
    return turns, np.zeros(3)


def xyzw(r):
    # All local turns in this example remain well below half a revolution.
    w = .5*np.sqrt(1+np.trace(r))
    skew = r-r.T
    return [skew[2, 1]/(4*w), skew[0, 2]/(4*w), skew[1, 0]/(4*w), w]


def clips(asset, rig, joints, scale, stride):
    for name, duration, count, sample in (
        ("Walk", PERIOD, 120, lambda u: walk(joints, u, scale, stride)),
        ("Signal", 2.5, 70, lambda u: signal(joints, u)),
    ):
        ticks = np.linspace(0., duration, count+1)
        samples = [sample(t/duration) for t in ticks]
        rotations = {key: [xyzw(r[key]) for r, _ in samples] for key in samples[0][0]}
        shifts = [s for _, s in samples]
        # Settle the badge over two lead-in cycles. One more frame on either
        # side supplies the neighbouring velocities for the loop boundary.
        chest = rig.names.index("chest")
        parents = np.stack([rig.pose(r, {"travel": shift})[chest] for r, shift in samples])
        loop = np.concatenate([parents[:-1], parents[:-1], parents, parents[1:2]])
        mount = joints["badge"]
        turns = swing(np.arange(len(loop))*duration/count, loop, pivot=mount,
                      tip=mount-Z*scale[2]*78, axis=Y, frequency=2., damping=.55, limits=(-12, 12))
        turns[-2] = turns[-count-2]  # exact loop closure
        rotations["badge"] = [xyzw(rotate(Y, turn)) for turn in turns[-count-2:-1]]
        asset.clip(name, times=ticks, rotations=rotations, translations={"travel": shifts})
