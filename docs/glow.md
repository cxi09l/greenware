# Make a lamp that can switch off

Give the lens its own material. Keep the housing separate so it stays dark.

```python
a.material("amber", base_color="#261902", glow=(1, .34, .06), glow_strength=2.4)
```

The colour is linear RGB in [0, 1]. For a swatch from a colour picker use a six-digit sRGB
string such as `glow="#ff9e45"`. Strength multiplies those linear channels, defaults to 1
and can go above 1. A material made with `atlas()` shares the glow across all its tiles.
Use a separate material for a single glowing sign. Add a halo, local lights and any emissive
textures in the game. Greenware lights the surface itself.

From the checkout, build [the lantern](../tests/fixtures/lantern.gw.py), then make a second
study with `brightness` at zero. The second folder keeps both versions available.

```sh
greenware build --program tests/fixtures/lantern.gw.py
greenware measure --bundle out/lantern
greenware build --program tests/fixtures/lantern.gw.py --params '{"brightness":0}' --out studies
greenware check --bundle studies/lantern --against out/lantern
greenware matrix --bundle out/lantern --engines three godot blender
```

The [importer guide](engines.md) explains how to set up a comparison.
Check the amber body and blue pilot at both distances. A game material bound to a role owns
its appearance, including glow. A game camera that clips the brightest channel can turn amber
yellow. Use an HDR display transform such as AgX in Godot. Greenware sets this only for the
temporary comparison view when emission exceeds white. Unity's built-in glTFast shader holds
one linear HDR colour. Matrix checks all three channels and derives the strength from that
colour. A black source gives no way to recover its multiplier. In Studio, add a project light
or choose Neon for the glowing part. Greenware reports the omission in its local import plan.

In Blender, **Update placed asset** keeps existing surface edits and refuses a change to the
authored material. Use **File → Import** for a second copy with new defaults. A generated role
gets its own variant when the authored colour, brightness or embedded images change. A material
the project provided under that role name still wins. Use a different role or an empty file to
see the authored version in that case.
