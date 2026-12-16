# Reading a three.js sampling check

If only the rendered comparison fails, Greenware repeats it on the same asset at
1024 pixels. The 256-pixel verdict stays in the result. A pass at the larger size
shows sensitivity to sample scale. It cannot establish whether the importer or a
material is correct.

Look in the bundle's `matrix/three` folder for `sampling-front.png`, or the
corresponding right or top view. The `-detail.png` file shows the larger check.
The four regions have the same native pixel scale within one file.

| Top left | Top right |
| --- | --- |
| Reference sheet | Engine output |
| **Bottom left** | **Bottom right** |
| Grey in both, pink only on the sheet, cyan only in the engine | White pixels contributed to the named colour sample |

For the exact counts read `checks.sampling_recheck.original_panels` and
`detail_panels` in the three.js report. Each view identifies the crop origin,
width and height, file digest, masks and shared pixel count. When several parts
have colour samples, the panel selects the largest measured hue difference and
breaks ties by channel difference. The same part is requested at both sizes.
An empty white mask means no colour sample was measured for that part.
The overlay compares alpha coverage above 127. A one-pixel difference against
an otherwise empty mask can account for the entire reported percentage.
