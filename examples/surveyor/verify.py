"""Check the delivered actions, including interpolation between Walk keys."""
import argparse

import numpy as np

from greenware import read
from greenware.motion import Skeleton, deform
from balance import PERIOD, SIDES, STANCE


def verify(path, stride):
    model = read(path)
    rig = Skeleton.from_built(model)
    assert set(model.clips) == {"Walk", "Signal"}
    assert abs(model.clips["Walk"]-PERIOD) < 1.e-5
    for part in model.parts:
        assert part.joints is not None
        np.testing.assert_allclose(part.weights.sum(axis=1), 1.)
    for name, duration in model.clips.items():
        np.testing.assert_allclose(model.pose(name, 0), model.pose(name, duration), atol=1.e-5)

    drift, depth, swing = 0., 0., 0.
    chest, badge = (rig.names.index(name) for name in ("chest", "badge"))
    for u in np.linspace(0, 1, 481):
        pose = model.pose("Walk", u*PERIOD)
        moved = rig.joints(pose)
        # The card should rotate relative to its parent, even in a plain-shirt build.
        relative = pose[chest, :3, :3].T @ pose[badge, :3, :3]
        swing = max(swing, abs(np.rad2deg(np.arctan2(relative[0, 2], relative[0, 0]))))
        for side, sign in SIDES.items():
            cycle = (u+(.5 if sign < 0 else 0)) % 1
            if cycle > STANCE:
                continue
            for joint in ("foot", "toes"):
                i = rig.names.index(side+"_"+joint)
                delta = moved[i]-rig.pivots[i]
                delta[1] -= stride*(cycle-STANCE/2)
                drift = max(drift, np.linalg.norm(delta))
        for part in model.parts:
            if part.group == "shoes":
                p = deform(part.positions, part.joints, part.weights, pose)
                depth = min(depth, p[:, 2].min())
    print(f"481 samples. Worst planted joint error {1000*drift:.3f} mm. Minimum sole z {1000*depth:.3f} mm.")
    assert drift < .001 and depth > -.001

    assert .1 < swing <= 12.01
    # Right palm points along +X at rest. At the wave it faces forward (−Y).
    i = rig.names.index("right_hand")
    signal = model.pose("Signal", 1.2)
    raised = rig.joints(signal)
    assert signal[i, 1, 0] < -.7
    assert raised[i, 2] > raised[rig.names.index("right_upper_arm"), 2]
    print(f"{len(rig.names)} bones. {len(model.parts)} weighted parts. Actions {model.clips}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle")
    parser.add_argument("--stride", type=float, default=1.04)
    args = parser.parse_args()
    verify(args.bundle, args.stride)
