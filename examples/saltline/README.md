# Saltline

A limestone town above a working harbour. A café and a broad stair stand at the
top of a high street that drops past terraced shops to a quay, a marina and a
container pier. Everything solid is a Greenware program in this directory. The
site adds only the sky, the water and the far ridges.

Coordinates are metres with +Z up; the street runs downhill toward +Y. A point
`(x, y, z)` is `(x, z, -y)` in Three.js and in the built GLB.

## Build

Copy the workshop, then build one program at a time. The whole town is a long build, so start with a single asset.

```sh
greenware examples --copy example:saltline --out programs
greenware build --program programs/saltline/street_pine.gw.py --out out
greenware build --program programs/saltline/townhouse.gw.py --out out --params '{"width":7,"floors":3}'
greenware build --program programs/saltline/saltline.scene.gw.py --out out/scene
```

`pack.py` makes the compact copy that the site plays. `distance.py` drops what is too small or hidden to see. `clearance.py`
checks boats, planting and support.

```sh
python programs/saltline/pack.py out/scene/saltline/saltline.scene.glb out/saltline.glb.gz
python programs/saltline/clearance.py out/scene/saltline/saltline.scene.glb
```

## Editing

| To change | Edit |
|---|---|
| Where anything stands | [layout.py](layout.py): the café corner, the two rows of houses, lamps, traffic, the harbour |
| A colour used across the town | [palette.py](palette.py) |
| Rails, blinds, shop fronts, the bar | [arch.py](arch.py) |
| Bark, needles, blooms, agave | [flora.py](flora.py), with painted sheets in [textures.py](textures.py) |
| Hulls, cargo boxes, bollards | [maritime.py](maritime.py) |
| Wheels and car bodies | [motoring.py](motoring.py) |
| Townspeople | [figures.py](figures.py) |

Each program declares its sizes in `PARAMS`, so a taller pine or a wider shop is
a parameter, not an edit. [kit.py](kit.py) gathers the pieces a program draws into
one mesh per material. It keeps colour per vertex, so about twenty material names
serve the whole town and the player can draw it in a few dozen calls. Vertex alpha
below one marks a piece too slight to stand on.

## Programs

| Program | What it builds |
|---|---|
| [cafe.gw.py](cafe.gw.py), [cafe_table.gw.py](cafe_table.gw.py), [barista.gw.py](barista.gw.py) | The corner café |
| [stair.gw.py](stair.gw.py), [upper_house.gw.py](upper_house.gw.py) | The stair and the shop at its head |
| [townhouse.gw.py](townhouse.gw.py), [roof_shade.gw.py](roof_shade.gw.py) | Terraced shops, houses and their roofs |
| [street_pine.gw.py](street_pine.gw.py), [pine.gw.py](pine.gw.py), [kerb_pine.gw.py](kerb_pine.gw.py) | Pines |
| [flowers.gw.py](flowers.gw.py), [daffodils.gw.py](daffodils.gw.py), [agave.gw.py](agave.gw.py) | Planting |
| [planter_wall.gw.py](planter_wall.gw.py), [planter_box.gw.py](planter_box.gw.py) | Beds and pots |
| [street.gw.py](street.gw.py), [lamp.gw.py](lamp.gw.py), [wires.gw.py](wires.gw.py) | The street and its furniture |
| [coupe.gw.py](coupe.gw.py), [truck.gw.py](truck.gw.py), [pedestrian.gw.py](pedestrian.gw.py) | Traffic and people |
| [quay.gw.py](quay.gw.py), [pontoon.gw.py](pontoon.gw.py), [crane.gw.py](crane.gw.py) | Harbour works |
| [freighter.gw.py](freighter.gw.py), [launch.gw.py](launch.gw.py), [sloop.gw.py](sloop.gw.py), [container.gw.py](container.gw.py) | Boats and cargo |
| [warehouse.gw.py](warehouse.gw.py), [harbor_block.gw.py](harbor_block.gw.py) | Waterfront buildings |
| [bridge.gw.py](bridge.gw.py), [skyline.gw.py](skyline.gw.py) | The far side of the strait |
| [saltline.scene.gw.py](saltline.scene.gw.py) | The town, from `layout.py` |

Everything follows plausible construction: bases meet the pavement, walls end in a pier or another wall,
rails stand on copings and doors have steps.

A scene holds at most 64 distinct assets (a program with one set of parameters),
and Greenware places assets without scaling them. Near-identical variants in
`layout.py` therefore share one size.

## Characters

[redline.gw.py](redline.gw.py) and [afterglow.gw.py](afterglow.gw.py) are skinned
figures with outfit slots and build on their own, so the player can switch
between them. Afterglow's trousers are modelled in [trousers.py](trousers.py), and
[refit.py](refit.py) sets her chest and closes her jacket. The other garments are
mesh data in the two `_clothing.py` files, placed by [costume.py](costume.py).

```powershell
greenware build --program programs/saltline/redline.gw.py --params '{"detail":"web"}' --out out/redline
greenware build --program programs/saltline/afterglow.gw.py --params '{"detail":"web"}' --out out/afterglow
```

Movement, cloth, soft tissue, muscle, the sky and the water belong to the site.
