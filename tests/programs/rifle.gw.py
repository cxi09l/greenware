"""A fairground game's inert signal prop. Its two scoreboard tiles have visual animation tracks."""
from greenware import Asset, box, cut, cylinder, drop, loft, slide

PARAMS = {"tile": 0.05}


def build(p):
    u = p.tile
    prop = Asset("rifle")

    # A recessed badge on a solid panel. The face, bumper and pennant read at a distance.
    badge = box(u, 2 * u, u, at=(1.3 * u, 0, .3 * u))
    panel = cut(box(2.4 * u, 7 * u, 3 * u), badge)
    body = prop.part(panel, group="receiver", material="plaster")
    front = prop.part(cylinder(1.3 * u, 6 * u, axis="-y", sides=8), group="barrel",
                      material="wood", on=body, at=(0, -3.5 * u, 0))
    prop.part(cylinder(1.65 * u, u, axis="-y", sides=8), group="bumper",
              material="cloth", on=front, at=(0, -5.9 * u, 0))
    rear = prop.part(loft([(1.8 * u, 1.8 * u), (1.5 * u, 2.4 * u), (2.6 * u, 3.6 * u)],
                          length=4 * u, axis="+y"), group="stock", material="wood",
                     on=body, at=(0, 3.5 * u, -.4 * u))
    handle = prop.part(box(1.6 * u, 1.8 * u, 3.5 * u), group="grip", material="cloth",
                       on=body, at=(0, 1.6 * u, -2.6 * u), turn=(-14, 0, 0))
    prop.part(box(1.8 * u, 2.3 * u, 2.2 * u), group="magazine", material="wood",
              on=body, at=(0, -1.5 * u, -2.4 * u), moves=slide("z", (-u, 0)))
    prop.part(box(.45 * u, 1.65 * u, .65 * u), group="bolt", material="metal",
              on=body, at=(-1.25 * u, 0, .2 * u), moves=slide("y", (0, 1.2 * u)))
    prop.part(loft([(1.4 * u, 2 * u), (.7 * u, .7 * u)], length=1.6 * u),
              group="sight", material="wood", on=body, at=(0, -.4 * u, 1.5 * u))

    prop.attach("muzzle", on=front, at=(0, -6.9 * u, 0))
    prop.attach("grip", on=handle)
    prop.attach("cheek", on=rear, at=(0, 2.5 * u, 1.1 * u))
    prop.collision(groups=["receiver", "barrel", "stock"], shape="capsule")
    prop.gameplay(surface={"receiver": "paint", "barrel": "wood", "stock": "wood"}, mass_kg=.8)
    prop.levels(receiver="keep", stock="keep", bolt=drop(from_level=1))
    return prop
