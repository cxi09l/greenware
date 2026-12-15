# The Pump Vault

The pumping station occupies seven six-metre bays. A catenary brick roof spans the nave. The service galleries rise above two tidal channels, joined to the central walkway by six short iron bridges. Four spill boxes face the walkway and a high overflow hangs over the channel at each end. Heavy locking dogs surround the iron shutters at the ends of the hall.

## Build and verify

Use [pumpvault.scene.gw.py](pumpvault.scene.gw.py) for the complete scene. All artwork is generated in this directory with Greenware and NumPy. The survey and the independent surface checks use the same placement table as the scene.

From a Windows checkout, build once through the drawing queue.

```powershell
$py = (Resolve-Path .venv/Scripts/python.exe).Path
& $py examples/pumpvault/audit.py
& $py examples/pumpvault/navigation.py --out out/pumpvault/navigation.json
& $py scripts/one_at_a_time.py --shared $py -m greenware build --program examples/pumpvault/pumpvault.scene.gw.py --out out/pumpvault
```

To work on one fitting, change the last command's program to `examples/pumpvault/lantern.gw.py`. Keep the sibling Python files together when moving the example. The scene uses each unique asset repeatedly. A viewer can instance matching meshes and materials while preserving the object transforms.

| Entry point | Model |
| --- | --- |
| [rib.gw.py](rib.gw.py) | A transverse stone rib, cast plates and supporting piers |
| [vault.gw.py](vault.gw.py), [crown.gw.py](crown.gw.py) | Closed vault and open rooflight variants |
| [causeway.gw.py](causeway.gw.py) | Wet stone flags, drains and central structure |
| [gallery.gw.py](gallery.gw.py) | Outer walk, service mains and side arch |
| [bridge.gw.py](bridge.gw.py) | Six treads and the open balustrades at a crossing |
| [pump.gw.py](pump.gw.py), [outlet.gw.py](outlet.gw.py) | Flywheel and spillway stations with their respective guardrails |
| [header.gw.py](header.gw.py) | The slotted head tank above the end bays |
| [lantern.gw.py](lantern.gw.py) | A caged lamp, centred at the light origin |
| [bulkhead.gw.py](bulkhead.gw.py) | Terminal floodgate and two barred tunnels |

Edit [survey.py](survey.py) for the placement rhythm. [masonry.py](masonry.py) and [machinery.py](machinery.py) define the shapes. [workshop.py](workshop.py) supplies local frames and metric UVs. [finishes.py](finishes.py) creates the lighting response of brick, stone and metal from coordinated periodic fields. Preserve vertex colours for the material tints.

## Walkways and effects

The scene uses metres with +Z up. Enter at negative Y looking towards positive Y. The flags stand at z = 0. The raised galleries stand at z = 0.96. The roof springs at z = 3.96 and reaches z = 8.28.

[navigation.py](navigation.py) prints the survey as JSON, or accepts an output path. The floor and water rectangles are `[x0, y0, x1, y1, z]`. Obstruction rectangles in `blocks` omit z. Allow for the walker's radius. Each stair has two endpoints in plan, a width, endpoint elevations and a tread count. Use the linear rise for smooth travel. For feet, the first 0.375 m of tread is 0.16 m above the approach and each subsequent tread adds another 0.16 m.

Each entry of `corridors` is an empty camera box given by its minimum and maximum corners. The independent audit checks the boxes against every placed triangle. Camera frames are eye, target and vertical field of view in degrees. A short camera rehearsal follows `track` along the axis of the hall. The two-dimensional `facing` vector gives its direction.

The viewer supplies animated water, spray, local lights and aerial effects. Use `water` for the surface bounds at z = −0.85. Use `falls` for the endpoints and dimensions of moving water below the four spill lips and `curtains` for the two broad overflows. The grating openings and their shaft targets are given in `shafts`. The `lamps` list centres a warm light inside each emissive glass enclosure.
