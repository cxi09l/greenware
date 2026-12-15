"""Far levels' switch, shared by the Python importers: the sidecar's pixel rule turned into each engine's units.

A level shows until its detail (`detail_m`, in the sidecar) would draw thinner than the sidecar's
`switch.detail_px` pixels. VIEW is the view the importers turn that into distances and screen sizes for
(a proposal: 1080 lines, a 60 degree vertical field of view)."""
from __future__ import annotations

import math

VIEW = {"lines": 1080, "fov_deg": 60.0}


def switch_distances(sidecar: dict) -> list[float]:
    """Where each level hands over to the next, in metres, at VIEW."""
    focal = VIEW["lines"] / 2 / math.tan(math.radians(VIEW["fov_deg"] / 2))
    return [lv["detail_m"] * focal / sidecar["switch"]["detail_px"] for lv in sidecar["levels"][:-1]]


def screen_sizes(sidecar: dict, sphere_radius_m: float) -> list[float]:
    """Unreal's LOD screen sizes: LOD k (k >= 1) is drawn below the screen size, the bounds sphere's diameter
    over the screen's height, at which level k-1 hands over. LOD 0's only needs to be larger than LOD 1's."""
    half = math.tan(math.radians(VIEW["fov_deg"] / 2))
    far = [sphere_radius_m / (d * half) for d in switch_distances(sidecar)]
    return [max(1.0, far[0] / 0.98) if far else 1.0, *far]
