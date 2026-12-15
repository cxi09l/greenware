# Gallery of Tides

Proposal for the architectural example. The Gallery is an original maritime observatory on a raised terrace. Six coffered bays link a western salon and an eastern gallery under a painted barrel vault. The tide clock anchors the north dais. Deep side aisles allow a visitor to get behind the colonnade and approach each picture. The entrance looks down the axis towards the clock and rose window.

## Survey

Metres, +Z up, entrance at −Y. The main floor is at z = 0. The room spans x = ±14 and y = ±21. Columns frame an 18 m nave. The painted barrel vault springs at z = 14 and reaches z = 23. The raised floor begins at y = 6 and z = 1.4. The clock and guardians stand on masonry bases included in the architecture.

## Building the scene

From a Windows checkout, use the shared drawing queue for this single build.

```powershell
$py = (Resolve-Path .venv/Scripts/python.exe).Path
& $py scripts/one_at_a_time.py --shared $py -m greenware build --program examples/gallery/tides.scene.gw.py --out out/gallery
```

The scene lands in `out/gallery/tides/tides.scene.glb`. The default includes the entire collection. The optional `exhibits` parameter also accepts `none`, `lions` and `statuary`. These leave the masonry bases in place. The painted works, surface textures, engraved plaques, inlaid marble and floor mosaic are calculated in Python during the build. Sea level, sunlight and atmospheric effects are initial conditions for the viewer.

## Independent models

Use the following sibling files. Build each with a local origin at the midpoint of its underside on the mounting surface, feet touching z = 0 and looking towards −Y. Do not include the mounting pedestal. The gallery scene places the pieces with the keyed positions in [tides.py](tides.py). One model serves both sides, with small opposing turns about Z.

| Program | Origin in the room | Maximum width × depth × height | Finish |
| --- | --- | --- | --- |
| `armillary.gw.py` | 0, 12, 3.60 | 8.30 × 8.30 × 8.30 | Gilt, polished bronze, lapis |
| `griffin.gw.py` | ±6, 8.5, 3.05 | 3.40 × 3.40 × 4.40 | Bronze with restrained patina |
| `lion.gw.py` | ±6, −6.25, 1.50 | 2.85 × 4.30 × 2.80 | Warm white Carrara |

An independent model returns an ordinary Greenware asset. A sculpture author can use the basic shared finishes or define their own including texture maps.

```python
from greenware import Asset, mesh
from tides import paint

PARAMS = {}

def build(p):
    model = Asset("griffin")
    paint(model, "bronze", "gilt")
    for key, role, positions, faces, normals in castings():
        model.part(mesh(positions, faces, normals=normals),
                   group="casting", key=key, material=role)
    return model
```

The gallery program supplies these placements for the complete collection.

```python
from tides import EXHIBITS

for model, key, at, yaw in EXHIBITS:
    scene.place(scene.asset(model + ".gw.py"), key=key, at=at, turn=yaw)
```

## Artwork

Each painting is 4.8 × 3.2 m, landscape aspect 3:2. The original procedural paintings come from `oils.painting('painting1')` through `oils.painting('painting6')`. The three western works are 1–3, the eastern 4–6, ordered from entrance to dais on each side. Their centres sit at x = ±13.8, y = −10.5, −3.5, 3.5 and z = 4.7. The paintings hang vertically with their tops up. The fresco from `oils.painting('fresco')` covers the 42 × 28.27 m barrel vault. Its image runs left to right from the entrance to the dais. The top meets the west spring and the bottom meets the east spring. Slim gilded ribs pass over the picture at each bay.

## Architecture and views

Openwork bronze fanlights and two rose windows pass sunlight through the side walls and gable ends. The barrel vault has an independent copper skin and a lower roof over each aisle. Four smaller cupolas cover suspended bells. Each face of the central octagon carries a different lunar phase. A sixteen-wind rose and sixty-four inlaid divisions mark the table beneath the armillary.

The repeated bays, towers, balustrades, statues and columns share their geometry. A viewer can instance meshes sharing geometry and material. Preserve the authored vertex colours for ambient relief on the leaves, scrolls, joints and sculpture. The floor uses the `paving` and `mosaic` materials on the `dais` node. The lower plane is at z = 0. Part of the same paving rises to z = 1.4 across the main stair.

## Lighting studies

The proposed afternoon sun is seen along (1, −0.32, 0.521). Each point below is on the plane of the bronze bars on the east side. Follow the opposite direction toward the object. These example lines clear both the clerestory and the inner arcade.

| Light through the window at | Destination |
| --- | --- |
| 14.34, −10.77, 7.68 | East lion at 6, −8.10, 3.34 |
| 14.34, −10.25, 8.685 | Compass pavement near −2.25, −4.94, 0.04 |
| 14.34, 4.55, 10.477 | East griffin at 6, 7.22, 6.13 |
| 14.34, 9.654, 8.95 | Side of the clock pedestal at 3, 13.28, 3.04 |

A lower sun at (1, −0.122, 0.2535) reaches the golden centre of the clock through (14.34, 10.252, 11.41). The `hero` frame is composed for an image aspect of 1.59. Use `threshold` for the full guardians and paintings and `apron` for the angled approach.

## Navigation

The ocean meets the stone quay at z = −3.5. The promenade stands at z = −2.4, with four stairs onto the terrace at z = 0. From there the visitor can enter the nave and continue past the solar clock to the north landing. The north stair leads outside again. Keep a narrow camera radius of 0.287 m when following this route between the griffins and the drum. The two wider side aisles also reach the dais.

[navigation.py](navigation.py) checks the clearances along four routes and prints a compact JSON survey with proposed cameras. Use Greenware metres for simulation. A glTF viewer converts each point (x, y, z) to (x, z, −y).

| Field | Meaning |
| --- | --- |
| `frames` | Eye, aim and vertical field of view in degrees |
| `lamps` | Centre of each amber lamp beside the eight seats |
| `boundary` | Upper bounds for absolute x, absolute y and the sum of the two |
| `floors` | Minimum x, minimum y, maximum x, maximum y and z, with later surfaces taking precedence |
| `stairs` | Interpolate between foot and head where a visitor is within half the width. Discrete step counts are included for foot contacts. |
| `blocks` | Minimum x, minimum y, maximum x and maximum y |
| `disks` | Centre x, centre y and radius |

The survey is deliberately separate from the simplified box colliders. It lets a walking camera move smoothly across the stair treads. The radial collision shape of the clock and the corner cuts of the quay are expressed directly. The curved upper walls and the vault stay outside the walking volume.
