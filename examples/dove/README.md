# Dove Wash

A desert wash with Joshua trees, flowering scrub, eroded rock and a road. The site's ride repeats this ground and adds the steel bridge and the Kestrel motorcycle.

```sh
greenware examples --copy example:dove --out programs
greenware build --program programs/dove/dove.scene.gw.py --out out
greenware build --program programs/dove/dove.scene.gw.py --params '{"runoff":1}' --out out/runoff
```

Start with one asset, such as `joshua.gw.py` or `kestrel.gw.py`. The whole scene is a longer build.

| File | What it makes |
|---|---|
| `dove.scene.gw.py` | The scene, its light and the placement of every plant |
| `bajada.gw.py` | The ground, from the `wash_` files below |
| `culvert.gw.py`, `trestle.gw.py` | The concrete culvert and the steel bridge |
| `joshua.gw.py`, `scrub.gw.py` | The two plants, with simpler distant versions |
| `kestrel.gw.py` | The motorcycle, with rolling wheels |
| `wash_land.py` | The shape of the ground and where things grow |
| `wash_rock.py`, `wash_plants.py` | Rock outcrops, scree and small ground plants |
| `wash_paving.py`, `wash_surfaces.py` | The road and the painted surface maps |

The rider, sky, distant ridges and controls belong to the site.
