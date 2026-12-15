# Pipit mail truck

[The model](pipit.gw.py) is a compact electric flatbed with two steering pivots,
four rolling wheels and a folding tailgate. The mail badge and fleet plates share
one texture atlas. The three levels keep the moving parts and lose small trim.

## Inspect the first build

From the [checkout root](../../README.md#build-a-bench) with Greenware active, run

```powershell
greenware build --program examples/pipit/pipit.gw.py
greenware picture --bundle out/pipit --clay --each
greenware measure --bundle out/pipit --contacts
greenware measure --bundle out/pipit --gaps chassis:sill sill:tray sill:nose
greenware picture --bundle out/pipit --cameras out/pipit/pictures/clay.cameras.json --no-follow --name finish --each
```

Open `out/pipit/pictures/clay.2.png` for the profile and `finish.2.png` for the
same camera in colour. Look for the steel support under the tray and clearance above
both tyres. Check both gate pins in the rear view, `finish.4.png`. The three measured gaps should read
zero. A gap of zero also occurs where parts interpenetrate.

The [contact check](../../docs/authoring.md#find-a-loose-part) groups 163 parts
into one connected set at full detail. Repeat with `--level 1` and `--level 2`
for 125 and 106 parts. The [wheel check](../../tests/test_pipit.py) separately
bounds wheel travel against fixed bodywork between both steering stops. The
axle and the spindle are the intended connections to each wheel.

## Lengthen the bed

```powershell
greenware build --program examples/pipit/pipit.gw.py --params '{"wheelbase":2.22,"enamel":"#18797A","fleet":49}' --out studies
greenware check --bundle studies/pipit --against out/pipit
greenware measure --bundle studies/pipit --contacts
greenware export --bundle out/pipit --out game/post-27 --runtime
greenware export --bundle studies/pipit --out game/post-49 --runtime
```

The front axle stays at Y = −0.98 m in the author frame. The second truck puts
the rear axle and tailgate 26 cm farther back. The cargo point moves 13 cm
and stays 76.8 cm above the ground, on the wooden floor. Both exports contain
`pipit.gw.json`. Keep the complete folder for each revision. Keep the Python
program outside the game for the next edit.

| Control or point | Meaning in the program |
|---|---|
| `steer_left` and `steer_right` | −28 to +28 degrees around Z, relative to rest |
| `roll_front_left`, `roll_front_right`, `roll_rear_left`, `roll_rear_right` | Wheel roll about local X. Wrap travel divided by the 0.297 m radius to ±π, then convert radians to degrees. |
| `tailgate` | 0 degrees closed, −90 degrees open |
| `gate_tip` | Rides on the tailgate. Check this point and the `gate` box after folding. |
| `cargo` and `roof_rack` | Attach a parcel or a roof accessory using the point's frame. |
| `front_left`, `front_right`, `rear_left`, `rear_right` | Wheel hub sockets for motion checks |

## Try both deliveries

With the two runtime exports above, run the local viewer from this checkout.

```powershell
.venv/Scripts/python.exe examples/pipit/preview.py game/post-27 game/post-49
```

Press **C** for clay, **6** to see the bed, then lower the gate and turn the
wheels. Select **Revised** and check that the pose stays put. Press **C** again
to see the new paint and plates. Compare **Near**, **Middle** and **Far** at
the same scale. Drag to orbit, scroll to zoom, and use **1** through **6** to
return to a fixed angle. Stop with **Ctrl+C** in the terminal. The preview serves
copies on localhost. It never writes to a delivery. Use `picture --clay` for
the repeatable Greenware renders.

## Keep a pose through the change

Load the first delivery under a game-owned holder. Call
[`setJoint(truck, "tailgate", -90)`](../../importers/greenware-three/README.md#pose-a-moving-part)
or [`Bundle.set_joint(truck, "tailgate", -90)`](../../importers/greenware-godot/README.md#pose-a-moving-part).
Set both steering controls to 18 degrees. Save and reopen the scene. Pass that truck
as the previous asset when loading the longer delivery. The open gate and turned wheels
should stay put relative to their pivots even when the camera switches levels. Reattach
the parcel to the new cargo point. Zero each control to see the revised rest position.

Before editing a variant, inspect its own copy of the program.

```powershell
greenware source --program studies/pipit/pipit.gw.py --params --json
```

For the teal truck, check for fleet 49 and a 2.22 m wheelbase. The checkout and
imported bundles may have no kept revision. If `source` is null, copy the original
program to an initialized workspace, build it with these parameters and keep the
returned source ID. Use this ID as the edit base for the working program. Pass
the values to keep with
`--params '{"wheelbase":2.22,"enamel":"#18797A","fleet":49}'` and write to a
new output directory. Compare with `--against studies/pipit`.

The game owns steering logic, suspension and driving physics. The visible windows are
opaque painted glass. Use the [engine guide](../../docs/engines.md) for installation and
project materials. Studio's single-level preview omits the lettering. Use
`greenware roblox --bundle studies/pipit --editable --run` for the [live
atlas](../../importers/greenware-roblox/README.md#bring-lettering-and-painted-surfaces-into-studio).
Check the number on the plate after changing `fleet` and reopening the model.

In [Studio's editable importer](../../importers/greenware-roblox/README.md#use-the-imported-data),
use `gw.move(truck, "tailgate", -90)` and `gw.socket(truck, "socket_gate_tip")`.
The second number in `project.mail.load_area_m` grows from 1.616 to 1.876 metres
when the wheelbase grows from 1.96 to 2.22 metres. The game's loading sound can
still use `surface.tray` for wood.
