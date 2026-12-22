"""Skin binding shared by the body and the fitted wardrobe.

Weights depend only on where a point is in the bind pose (mm, +Z up, front -Y), so skin and
the clothes over it move together. Up to four bones per vertex, by the names figure.py uses.
The top of the neck also turns with the head: body skin, the neck join and the base layer take
that share (follow_head), so a turtleneck stays over the neck inside it. Stiff collars do not.
"""
import numpy as np


def _ease(u):
    t = np.clip(u, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def neck_share(y):
    """Share of the head bone at height y (mm above the head joint)."""
    return _ease((np.asarray(y, float) + 45.0) / 70.0)


def _cap4(columns):
    names = list(columns)
    raw = np.maximum(0.0, np.stack([np.asarray(columns[k], dtype=float) for k in names], 0))
    if raw.shape[0] > 4:
        drop = np.argsort(raw, axis=0)[:-4]
        np.put_along_axis(raw, drop, 0.0, axis=0)
    total = raw.sum(0)
    empty = total <= 1e-12
    if np.any(empty):
        raw[0, empty] = 1.0
        total = raw.sum(0)
    raw /= total
    return {k: raw[i] for i, k in enumerate(names) if np.any(raw[i] > 1e-8)}


def _bind(q, M, follow_head=False):
    x, y, z = q.T
    u = np.abs(x)
    H = M["hips"][2]
    S = M["left_upper_arm"][2]
    A, E, R = (M["left_" + k][0] for k in ("upper_arm", "lower_arm", "hand"))
    hip = _ease((z - H + 3.0) / 174.0)
    rib = _ease((z - M["chest"][2] + 106.0) / 194.0)
    # A short thigh ramp keeps the trouser fork and seat from collapsing on a high step.
    legs = _ease((H + 71.0 - z) / 100.0) * _ease((u + 12.0) / 79.0)
    legs = np.maximum(legs, _ease((H - 71.0 - z) / 87.0))
    pelvis = (1.0 - hip) * (1.0 - legs)
    # A long ramp on the joint: a short one folds the knee pads to a point in a crouch.
    kneeflex = _ease((M["left_lower_leg"][2] + 75.0 - z) / 150.0)
    ankle = _ease((151.0 - z) / 97.0)
    toe = ankle * _ease((-y + M["left_toes"][1] + 28.0 + np.maximum(0.0, u - M["left_foot"][0]) * 0.4) / 47.0)
    collar = _ease((u - A + 167.0) / 165.0) * _ease((z - S + 216.0) / 182.0)
    neck = _ease((z - S - 7.0) / 118.0) * (1.0 - _ease((u - 50.0) / 81.0))
    # Farther along the arm, include the low edge of the sleeve in the same
    # elbow and wrist weight ramps as the upper edge.
    arm_band = np.maximum(_ease((z - S + 153.0) / 83.0),
                          _ease((u - A - 15.0) / 90.0) * _ease((z - S + 280.0) / 100.0))
    reach, width = M["shoulder_ramp"]
    arm = _ease((u - A + reach) / width) * arm_band
    # The arm flexes toward -y. The inside of the elbow blends over 90 mm on the
    # joint; the outside blends over 70 mm a little way down the forearm.
    inside = _ease((40.0 - y) / 80.0)
    span = 70.0 + 20.0 * inside
    elbow = _ease((u - E - 15.0 * (1.0 - inside) + span / 2.0) / span) * arm_band
    handw = _ease((u - R + 29.0) / 46.0) * arm_band
    shoulder = np.maximum(collar, arm)
    weights = {
        "hips": pelvis,
        "spine": hip - rib,
        "chest": rib * (1.0 - neck) * (1.0 - shoulder),
        "neck": neck * rib,
    }
    for s, key in ((1.0, "left_"), (-1.0, "right_")):
        side = (x * s >= 0.0) if s > 0 else (x * s > 0.0)
        for name, value in (
            ("upper_leg", legs * (1.0 - kneeflex)),
            ("lower_leg", kneeflex - ankle),
            ("foot", ankle - toe),
            ("toes", toe),
            ("shoulder", (shoulder - arm) * (1.0 - neck) * rib),
            ("upper_arm", arm - elbow),
            ("lower_arm", elbow - handw),
            ("hand", handw),
        ):
            weights[key + name] = np.maximum(value, 0.0) * side
    if follow_head:
        share = neck_share(z - M["head"][2])
        if share.any():
            weights = {name: value * (1.0 - share) for name, value in weights.items()}
            weights["head"] = share
    return _cap4(weights)
