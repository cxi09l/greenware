# Meridian Anchorage

A static orbital shipyard and six-gate departure lane. Each of the seven Greenware models also builds independently. The moving vessel, controls and background belong to the host.

## Run

From the checkout root in PowerShell, using the prepared Greenware environment,

```powershell
$py = (Resolve-Path .venv/Scripts/python.exe).Path
& $py -B examples/berth/inspection.py
& $py scripts/one_at_a_time.py --shared $py -m greenware build --program examples/berth/berth.scene.gw.py --out out/berth
& $py scripts/one_at_a_time.py --shared $py -m greenware check --bundle out/berth/berth
& $py -B examples/berth/channel.py > out/berth/channel.json
```

Load `out/berth/berth/berth.scene.glb` alongside the survey JSON. Keep each repeated model and material instanced. The source scene has 30 placements, including the quays, cradle, orbital station, markers and tracking relays. To build just one, substitute a model such as `examples/berth/relay.gw.py` for the scene program. Keep this directory together for its local Python helpers.

## Fly the channel

Coordinates are metres with +Z up in Greenware. The vessel starts at the origin, bow along −Y. Convert a point or direction to Three.js with `(x, z, -y)`. All survey positions are world coordinates. Each `frames` entry holds the eye, target and vertical field of view in degrees. `sun` points toward the key light.

Keep a straight heading through `dock.freeAt`, when the vessel centre reaches −2115 m along Y. In the dock, the corridor extends 290 m on both sides of its centre and stays clear above −260 m. The layout was checked for a hull reaching 224 m to each side, down to −202 m and aft to +974 m.

Cross the `gates` in order. Each gate guarantees a clear 940 m radius in the XZ plane through its 100 m half-depth. `markRadius` is a suggested centre target for an aligned hull. Use the full hull envelope when banking or turning. `signals` and `beacons` give luminous detail positions. `markers` and `relays` use conservative exclusion radii. Choose a far clip of at least `far` metres when framing the whole route.

## Change the layout

Edit the rib stations, gate centres, relay transforms and station placement in `channel.py`. The same functions supply scene placement and the survey. Rebuild both after edits. `inspection.py` checks float32 triangles, shading normals, texture charts, connected components, both station bridges, landing pad interference and passage dimensions with drawing disabled. These checks cover the static geometry and clearances. The host remains responsible for steering and collision response.
