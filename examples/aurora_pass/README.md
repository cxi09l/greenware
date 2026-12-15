# Aurora Pass

Milo waits on a snowbound platform with two bags and a luggage trolley. The station is a set of
editable models. Start with the [shelter](shelter.gw.py) for painting, the [porter](porter.gw.py)
for rigging or the [trolley](trolley.gw.py) for mechanical motion.

From the [checkout root](../../README.md#build-a-bench), the development environment includes
the `skin` and `solids` extras. For an installed wheel, use `skin` for the porter and
`solids` for the trolley. The full scene uses both. Put Node.js on PATH for the porter's
far levels. Greenware includes the pinned meshoptimizer archive.

To follow these commands outside a checkout, first run
`greenware examples --copy example:aurora_pass/summit --out examples`.

## Paint the shelter

```powershell
greenware build --program examples/aurora_pass/shelter.gw.py
greenware build --program examples/aurora_pass/shelter.gw.py --params '{"palette":"sunrise"}' --out studies
greenware check --bundle studies/shelter --against out/shelter
```

Compare the dusk and sunrise mosaics in `out/shelter/sheet.png` and `studies/shelter/sheet.png`.
Try `alpenglow` for a third palette. The mural spans 3.24 m and uses a 144 × 64 tile layout.
Changing the palette also recolours the enamel, metalwork and timber. Keep the seat sockets
and the end connections in place when revising the roof.

## Dress Milo and load the trolley

```powershell
greenware build --program examples/aurora_pass/porter.gw.py --params '{"scarf":"#efac32"}'
greenware measure --bundle out/porter --detail full
greenware build --program examples/aurora_pass/trolley.gw.py --params '{"ticket_no":193,"wear":0.35}'
greenware check --bundle out/trolley
```

- The porter faces −Y. `coat`, `scarf`, `brass` and `boots` change colours. The pattern
  coordinates inside the program are millimetres. The exported asset uses metres. Check
  the grip, cuffs, bag handle and shoulder as the test clip bends the arm.
- The trolley's `width` spans the rub rails. `grip_height` locates the handle. Try a 0.65 m
  width or a 1.03 m grip. Keep the luggage points level and distinguish wheel roll from caster
  steering. The game supplies motion along its own route.
- Stay with the individual asset when checking joints or deformation. The scene workflow
  checks placement and appearance at rest.

## Turn the trolley and both bags

```powershell
greenware build --program examples/aurora_pass/summit.scene.gw.py --params '{"trolley_yaw":32}' --out studies
greenware measure --bundle studies/summit
greenware picture --bundle studies/summit
greenware check --bundle studies/summit
```

The [layout](summit.scene.gw.py) uses the same angle to place `delivery`, `morning_case`
and `overnight_case`. Check both bags against the bed and the caster clearance against the
platform edge. The 32° study has 14 asset variants in 30 placements. It stores 93,500
triangles and draws 111,580 with 69 material draws.

An individual asset study leaves the scene defaults intact. To put the sunrise mural in
the scene, add `params={"palette": "sunrise"}` to the `arrival_hall` placement. Keep its
key. Build again and try a [scene import](../../docs/engines.md#scenes).
