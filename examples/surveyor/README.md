# Surveyor

A walking field worker with a removable reflective vest, a swinging ID badge and a right-hand signal. The six Python files travel together. Change the proportions once to rebuild the clothes, the rig and both actions.

## Try two fits

Run these commands from the folder containing the example. The second build keeps the first bundle available for comparison.

```sh
greenware build --program surveyor.gw.py --out out/field
python verify.py out/field/surveyor

greenware build --program surveyor.gw.py --params '{"height":1.58,"breadth":1.08,"stride":0.92,"vest":false}' --out out/trail
python verify.py out/trail/surveyor --stride 0.92
```

In a Greenware development checkout, run builds through the shared drawing queue from the repository root.

```powershell
$py = (Resolve-Path .venv/Scripts/python.exe).Path
& $py scripts/one_at_a_time.py --shared $py -m greenware build --program examples/surveyor/surveyor.gw.py --out out/field
& $py scripts/one_at_a_time.py --shared $py examples/surveyor/verify.py out/field/surveyor
```

| Parameter | Default | What changes |
| --- | --- | --- |
| `height` | 1.74 m | Floor to head crown, 1.54–1.98 m. The hat adds another 21 mm at default height. |
| `breadth` | 1 | Width multiplier, 0.86–1.18. Depth scales by its square root. |
| `stride` | 1.04 m | Distance for **two** steps, 0.82–1.18 m. Use the same value in `verify.py`. |
| `vest` | true | Include the `SafetyVest` slot, its pockets and ID card. The shirt and bones remain in both versions. |

## Play the result

Open `out/field/surveyor/surveyor.glb` in a skinned glTF viewer. Choose an animation by **name**. The initial `test` action is Greenware's diagnostic bone sweep. The bundle picture shows the rest pose.

- Loop `Walk` and move the **outer game object** along the facing direction by `stride / 1.15` metres per second, about 0.90 m/s by default. Greenware uses −Y forward and +Z up. The GLB uses +Z forward and +Y up. Scale the travel speed when you change playback speed.
- Play `Signal` once while stationary. It lasts 2.5 seconds. Watch the shoulder turn, elbow bend and hand return to rest.
- Hide `SafetyVest` during either action to see the shirt underneath. The garment has its own node and shares the existing skeleton.

## Adapt the example

1. [surveyor.gw.py](surveyor.gw.py) converts a design in millimetres to metres. Both the shape tables and the joint centres use this one scale. Keep vertex colours enabled for the six material finishes.
2. [cut.py](cut.py) turns sections into triangles. Each row gives height, centre X, centre Y, half width and half depth. In [fieldwear.py](fieldwear.py), the vest, zipper and pocket flaps all sample the same `trunk` weight field. Change a shirt station to see the overlayer follow it. Separate accessory parts use a bone name for a rigid attachment. [expression.py](expression.py) places the eyes, brows and mouth on the same surface used for the face.
3. [balance.py](balance.py) builds the bones in parent order. `walk` solves both ankle targets with `two_bone` after limiting the pelvis height to the shorter reach. The `travel` root carries lateral sway and vertical bounce. Rotations are relative to the parent in resting asset axes. `clips` gives the chest motion two cycles to settle the badge hinge, then writes the last cycle with `Asset.clip`.
4. [verify.py](verify.py) reads the built bundle. It samples between keys, checks loop closure and weight sums, and compares both planted foot and toe joints to the intended travel. It also checks sole penetration and the raised wrist. Repeat the visual checks after changing the profile or adding an action.

This compact example uses level soles on flat terrain, fixed finger curls, separate sculpted facial features and layered garment shells. The badge hinge has angular limits. Check clearance yourself when fitting a larger card, changing the sleeve or introducing a deeper bend.
