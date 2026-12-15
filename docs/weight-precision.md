# Choose the precision of a weighted mesh

Greenware stores explicit bone shares in eight bits by default. Use
`weight_bits=16` when a small rounding error can open a fitted seam or
push one moving layer through another. The choice belongs to each
`mesh` with `weights`. Automatic skinning keeps its eight-bit rule.
You can mix both precisions in one asset.

```python
from greenware import Asset, mesh


def build(p):
    a = Asset("fold")
    root = a.bone("base", length=.20)
    a.bone("tip", on=root, length=.20)
    points = [[-.03, 0., z] for z in (.15, .20, .25)]
    points += [[.03, 0., z] for z in (.15, .20, .25)]
    faces = [[0, 3, 1], [1, 3, 4], [1, 4, 2], [2, 4, 5]]
    w = [.125, .5, .875] * 2
    strip = mesh(points, faces, weights={"base": [1-x for x in w], "tip": w},
                 weight_bits=16, two_sided=True)
    a.part(strip, on=root, group="fold", material="cloth")
    return a
```

Keep copied edge vertices at the same bind position, use the same bone
names and reuse the same share values, input data type and bit count.
For example, a 50/50 row gives the first bone in lexical order 128 of
255 units at eight bits and 32,768 of 65,535 at sixteen bits. If two
bone transforms place the same point 400 mm apart, that half-step
rounding moves it by about 0.78 mm or 0.0031 mm, respectively.
Using different precisions on either side can leave a gap.

## Storage and delivery

Each row has up to four nonzero shares and must sum to one within a
millionth. Greenware awards leftover units by largest remainder, with
lexical bone names breaking ties. A row always begins with four one-byte
indices. Its four unsigned shares use one or two bytes each. The packed
row therefore takes 8 or 12 bytes in the little-endian parts file.
Existing eight-bit records omit `weight_bits` and keep their layout.

When any part uses sixteen bits, the bundle's
`skeleton.weights.authored_weight_bits` maps each explicitly weighted
part number, as text, to its bit count. Normal splits and UV seams copy
the original row. Simplification keeps the rows of the retained vertices.
The GLB still carries float32 `WEIGHTS_0` and byte `JOINTS_0` at every
level. A target can quantize or prune weights on import.

Use [the rigging guide](rigging.md) to pose the exported influences.
Measure the closest gap and check the seam at the deepest bend and once
more after import in the game. Higher precision cannot correct a misplaced
pivot, poorly spaced loops or mismatched source values.

[Check an imported bend](playback.md) compares clearance in decoded and engine-posed layers.
