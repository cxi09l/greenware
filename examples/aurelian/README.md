# Aurelian

A 1,873 metre ship with open galleries down each side. The bow points along negative Y.
The program builds one half, reflects the vertices and normals, and reverses triangle
winding across the centre line. The same ship can fly above a separate dock in the viewer.

## Change the arches

From the folder containing `aurelian/`, run

```sh
greenware build --program aurelian/aurelian.gw.py --out six
greenware build --program aurelian/aurelian.gw.py --params '{"arches":3}' --out three
greenware check --bundle three/aurelian --against six/aurelian
```

Compare the broadside views at the same scale. Three stations open larger gaps. The feet
grow to meet the deck and the paired arch at each end keeps its position. Set `arches = 3`
in `aurelian.gw.py` to keep that version as the default. Choose any whole number from 3 to 6.

## Where to edit

- `hull.py` defines longitudinal profiles. Check them before changing a support.
- `transoms.py` samples each arch along the local hull profile. `BAYS` holds the six original stations.
- `corona.py` and `city.py` build the stern ring and the upper terraces.
- `enamel.py` controls the materials. `signals.py` places the running lights.
- `shipyard.py` owns mirrored construction. Check both sides after changing a surface.

The GLB contains the ship. Use `greenware examples --copy example:berth --out .` to work
on the dry dock too. The planet, engine light trails and camera flight belong to the viewer.
