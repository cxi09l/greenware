"""The building's walls, its front and east walls unwrapped with a checker on them: each square 25 cm at 96 texels
a metre."""
import numpy as np

from greenware import Asset, box, cut, loft, tube

PARAMS = {}


def checker(size=1024, square=24):
    rows = (np.arange(size) // square) % 2
    light = (rows[:, None] ^ rows[None, :]).astype(np.uint8)
    image = np.where(light[..., None] == 1, [235, 225, 205], [70, 80, 110]).astype(np.uint8)
    return image


def build(p):
    asset = Asset("uv_shelter")
    asset.material("plaster", base_map=checker(), roughness=0.8)
    asset.material("roof", base_color="#7a4a3a")
    asset.material("stone", base_color="#9a9a92")

    def block(group, x0, x1, y0, y1, z0, z1):
        asset.part(box(x1-x0, y1-y0, z1-z0, at=((x0+x1)/2, (y0+y1)/2, (z0+z1)/2)), group=group, material="stone")

    block("floor", -3, 3, -2, 2, 0, .16)
    block("back", -3, 3, 1.82, 2, .16, 2.86)
    block("west", -3, -2.82, -1.82, 1.82, .16, 2.86)
    # The building's front wall: an entry and a window cut through it.
    front = box(6, .025, 2.70, at=(0, -1.9875, 1.51))
    entry = box(1.20, .5, 2.42, at=(-1.0, -2, 1.06))
    window = box(1.80, .5, 1.05, at=(1.40, -2, 1.575))
    asset.part(cut(front, entry, window), group="front_wall", material="plaster")
    east = box(.025, 3.64, 2.70, at=(2.9875, 0, 1.51))
    side_window = box(.5, 1.88, 1.05, at=(3, .02, 1.575))
    asset.part(cut(east, side_window), group="east_wall", material="plaster")
    # A bent rail beside the entry, curved, so a seam is cut along it.
    asset.part(tube(1.2, 0.05, bend=40), group="rail", material="plaster", at=(-2.2, -2.3, .16))
    gable = [(-3.20, 0), (3.20, 0), (3.20, .12), (0, .69), (-3.20, .12)]
    asset.part(loft([gable], 4.50, axis="+y", at=(0, -2.25, 2.86)), group="roof", material="roof")

    asset.unwrap(["front_wall", "east_wall", "rail"], texels_per_metre=96, size=1024)
    asset.levels(count=2)
    return asset
