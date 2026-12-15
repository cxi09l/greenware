# Trail stop

[bench.gw.py](bench.gw.py) starts with four cedar boards on two painted supports. Its origin
is on the ground, directly below the seat centre. Try it from the [checkout root](../../README.md#build-a-bench).

```powershell
greenware build --program examples/trailstop/bench.gw.py
greenware measure --bundle out/bench
greenware measure --bundle out/bench --contacts
greenware check --bundle out/bench
```

Use `out/bench/sheet.png` to inspect the profile, gaps and distance views.
The seat top is 0.45 m high. The frame is 0.32 m narrower than the seat. Each end overhangs
by 0.16 m measured from the support centre. The sitting points follow those supports.

The contact report should show one connected set. Repeat with `--level 1` and
`--level 2` to check the far levels. The back boards and the uprights share a
ten-degree tilt. At each board height the program calculates the face of the
upright, then places the board against it. Rounding those positions to centimetres
left a gap of about a millimetre, too small to judge from the sheet.

| Width | `left` along X | `right` along X | Seat height |
|---|---:|---:|---:|
| 1.4 m | −0.54 m | 0.54 m | 0.45 m |
| 1.8 m | −0.74 m | 0.74 m | 0.45 m |

### Try an edit

```powershell
greenware build --program examples/trailstop/bench.gw.py --out studies --params '{"width":1.8,"paint":"#20458b"}'
greenware check --bundle studies/bench --against out/bench
greenware measure --bundle studies/bench --detail full
```

Inspect the positions as well as the names. `--against` reports changes to the names a game
may use. Width is a dimension, so read it from the bounds. The colour is an sRGB hex value.
The program rejects widths outside 0.95–2.1 m.

To compare the original width with both ends of its range, run
`greenware build --program examples/trailstop/bench.gw.py --extremes 3`.
Open `out/bench.extremes/extremes.png`. The three seats use one scale. Check
the narrowest with `greenware measure --bundle out/bench.extremes/width-lowest --contacts`.
This comparison leaves the original `out/bench` in place.

### Recover from a budget miss

The original exercise used `box(*size, radius=.006)` for every beam. That rounded all twelve
edges and the corners. The bench reached **16,748 triangles**. The current beam uses
`bevel(box(*size), width=.004, segments=1)`. It cuts a narrow highlight into each edge and
drops the cut at the next distance.

| Detail | Triangles | Material draws | What changes |
|---|---:|---:|---|
| Near | 972 | 4 | Brass fasteners and bevels |
| Middle | 204 | 4 | Smooth boards with a brass plaque |
| Far | 192 | 3 | Plaque drops away |

To repeat the failure, copy the program into a personal workspace, keep the file name
`bench.gw.py` and change just the shape in `beam`. Build the copy with the original target.
Open `out/bench.failed/sheet.png` and measure `out/bench.failed`. The ordinary bundle stays
available. Restore the bevel, rebuild, and verify `out/bench`. Importers reject the failed
copy even after a rename.

For a game, use the two simple collision boxes and keep the detailed boards visual.
See [the delivery guide](../../docs/engines.md) for engine differences.
