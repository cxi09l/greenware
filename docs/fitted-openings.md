# Fit a trim piece to a curved opening

Use one dimension for both surfaces. Start by checking the silhouette from the front, the depth from the side and the opening from behind. Then measure the mesh. A closed part can still be in the wrong place.

## Recess a dial

In [housing.gw.py](../tools/benchmark/fixtures/housing.gw.py), the box is centred, but a cylinder starts at its foot. The cutter starts at −45 mm and extends 90 mm along +Y through a 64 mm housing. Starting at the centre would leave a solid front. Use the same 63 mm radius and 64 sides for the cut and the bezel seat. Subtract 5 mm for the dial radius. A separate back covers the opening from behind.

## Wrap a cuff

In [cuff.gw.py](../tools/benchmark/fixtures/cuff.gw.py), a 34 mm inner radius plus a 4 mm wall gives the 38 mm outer radius used for both trims. Use the same angle, rotation and side count. The chamfer reduces the wall to 3 mm at the ends. For a strip whose first and last points sit at different heights, repeat the first point to close the profile explicitly. Otherwise the closing edges can pass through the axis.

## Compare the variants

From a checkout with Greenware installed, run these commands. For the comparison, save `{"fitted":false}` to `loose.json` and replace `--out fitted` with `--out loose --params "@loose.json"`. Change the bundle paths to match.

```sh
python -m greenware build --program tools/benchmark/fixtures/cuff.gw.py --out fitted
python -m greenware check --bundle fitted/cuff
python -m greenware measure --bundle fitted/cuff --gap 0 1
python -m greenware measure --bundle fitted/cuff --contacts
python -m greenware picture --bundle fitted/cuff --kind orbit --name inspect
```

Repeat with the housing and inspect the back. Both variants of each example passed the rebuild check. Every part was closed. The loose cuff had three contact sets and a 3.998 mm gap to the first trim. The fitted cuff had one set and zero measured gap. On the loose housing the lip still touched the case, so the minimum gap was zero even though the 57 mm seat left 6 mm of radial clearance. Verify the radius at the seat itself.

The cuff fix changes one radius expression. The housing fix shares the cut radius and adds a backing part. Neither requires a new shape type. Contact and closure do not prove a single watertight solid or a manufacturing tolerance.
