# Reading a three.js sampling check

When only a rendered comparison fails, Greenware checks the same asset again at
1024 pixels. A warning can accompany a pass in two narrow cases.

* A single part covers fewer than 120 pixels on each side of the comparison
  with a mean cross-section of at most two pixels. The larger view must have
  at least 120 pixels in common.
* A hue failure uses 30 to 119 shared pixels. The same group in the same
  larger view must have a measurable hue and at least four times the samples.

Both loads must verify identical files. All views and all other checks must
pass. Missing geometry, an unavailable repeat or too little evidence still
fails. The original 256-pixel measurements stay in `checks.pictures`.
For a qualified pass, `checks.sampling_recheck` records `original_ok`,
`original_mismatches`, the larger measurements and the reasons in `qualified`.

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
