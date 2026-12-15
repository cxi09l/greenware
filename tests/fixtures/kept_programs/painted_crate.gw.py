"""Textured crate exercising base_map, mr_map, solid tint, metallic brass, and alpha MASK/BLEND."""
import numpy as np
from greenware import Asset, box, cylinder, ribbon

PARAMS = {"size": 0.5}


def _checker_rgba(n: int = 64) -> np.ndarray:
    y, x = np.mgrid[0:n, 0:n]
    quad = ((x >= n // 2) ^ (y >= n // 2))
    img = np.zeros((n, n, 4), dtype=np.uint8)
    img[quad] = [215, 25, 25, 255]    # red quadrants
    img[~quad] = [25, 85, 225, 255]   # blue quadrants
    return img


def _mr_map(n: int = 64) -> np.ndarray:
    y, x = np.mgrid[0:n, 0:n]
    img = np.zeros((n, n, 4), dtype=np.uint8)
    img[..., 1] = np.where(x < n // 2, 45, 235)   # G = roughness
    img[..., 2] = np.where(y < n // 2, 220, 20)   # B = metallic
    img[..., 3] = 255
    return img


def _mask_frame(n: int = 64) -> np.ndarray:
    y, x = np.mgrid[0:n, 0:n]
    border = (x >= 10) & (x < n - 10) & (y >= 10) & (y < n - 10)
    hole = (x >= 22) & (x < n - 22) & (y >= 22) & (y < n - 22)
    img = np.zeros((n, n, 4), dtype=np.uint8)
    img[border & ~hole] = [245, 210, 35, 255]
    return img


def build(p):
    a = Asset("painted_crate")
    s = p.size
    a.material("crate", base_color=(1.0, 1.0, 1.0), base_map=_checker_rgba(), mr_map=_mr_map(), roughness=1.0, metallic=1.0)
    a.material("lid", base_color=(0.12, 0.58, 0.32), roughness=0.72, metallic=0.0)
    a.material("brass", base_color=(0.95, 0.78, 0.25), metallic=0.95, roughness=0.18)
    a.material("emblem", base_color=(1.0, 1.0, 1.0), base_map=_mask_frame(), alpha_mode="MASK", alpha_cutoff=0.5,
               double_sided=True)
    a.material("glass", base_color=(0.25, 0.75, 0.95, 0.4), roughness=0.12, metallic=0.0, alpha_mode="BLEND")
    body = a.part(box(s, s, s * 0.8), group="body", material="crate")
    a.part(box(s * 1.06, s * 1.06, s * 0.09), group="lid", material="lid", on=body, at=(0, 0, 0.0))
    a.part(cylinder(0.03, s * 0.36, sides=16), group="handle", material="brass", on=body,
           at=(-s * 0.18, -s * 0.54, -s * 0.12), turn=(0, 90, 0))
    a.part(ribbon(s * 0.36, s * 0.36), group="emblem", material="emblem", on=body,
           at=(0, -s * 0.515, -s * 0.62))
    a.part(box(s * 0.04, s * 0.22, s * 0.22), group="pane", material="glass", on=body,
           at=(s * 0.52, 0, -s * 0.52))
    return a
