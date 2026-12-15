# Aurelian departure

Render one silent 18-second orbital pass at 24 fps. The camera starts over the bow, comes alongside, passes the sunlit spire and falls behind as the ship accelerates. Choose 16:9 or a separate 9:16 shot. Both use the staged Greenware GLB and the same ocean-world shader as the site.

## Local production

Run from the checkout root with the site dependencies and Python environment available. The tools use Python with Playwright, Pillow and NumPy, an installed Chrome browser with WebGL 2, Node.js with `stripTypeScriptTypes`, FFmpeg with libx264 and ffprobe. Set `GREENWARE_CHROME` if Chrome is outside the normal install path. A temporary loopback server exposes just the selected GLB and the modules for the shot.

The default GLB comes from `site/src/data/aurelian.model.json`. Output stays under `site/.local/films/aurelian/<take>/`. Pick a fresh take name when inputs or render settings change. Each command uses its own exclusive drawing ticket.

```powershell
$python = (Resolve-Path .venv/Scripts/python.exe).Path
$film = (Resolve-Path site/scripts/films/aurelian).Path
& $python scripts/one_at_a_time.py $python "$film/render.py" proof
& $python scripts/one_at_a_time.py $python "$film/review.py" proof
```

The first command renders a moving 960 × 540 proof to `aurelian.mp4`. The second decodes the movie and creates `frames.jpg` and a full set of `strip*.jpg` sheets. Add `--portrait` to every render command with new take names for the tall version. For an individual framing check, try `render.py scout --portrait --scout 0 146 250 308 431` in the same queue.

### Build the ship in a fresh checkout

If the site GLB has not been staged, build an [Aurelian](../../../../examples/aurelian/aurelian.gw.py) and make a [compact standalone copy](../../../../docs/runtime-optimization.md). These commands leave the site model and manifest untouched.

```powershell
& $python scripts/one_at_a_time.py --shared $python -m greenware build --program examples/aurelian/aurelian.gw.py --out out/film-source
& $python scripts/one_at_a_time.py --shared $python -m greenware.optimize --bundle out/film-source/aurelian --profile compact --out out/film-model
& $python scripts/one_at_a_time.py $python "$film/render.py" local --ship out/film-model/aurelian.glb
```

Keep the same `--ship` argument for that model's master. For the three-arch version, pass `--params '{"arches":3}'` to `greenware build`, use fresh source and model folders, and point the alternate render at its compact copy.

### Render numbered plates

For production, `--master` renders at 1.75× the delivery dimensions, with four time samples over a 162° shutter. It resolves to numbered HD PNGs. The frame numbers are absolute. `--first` is inclusive and `--stop` exclusive.

```powershell
& $python scripts/one_at_a_time.py $python "$film/render.py" full --master --first 0 --stop 144
& $python scripts/one_at_a_time.py $python "$film/render.py" full --master --first 144 --stop 288
& $python scripts/one_at_a_time.py $python "$film/render.py" full --master --first 288 --stop 432
& $python scripts/one_at_a_time.py $python "$film/assemble.py" full --match proof
& $python scripts/one_at_a_time.py $python "$film/review.py" full
```

For a parameter edit, build the alternate vessel with the same origin, units and engine locations. Provide its GLB via `--ship out/<bundle>/aurelian.glb`. Use a new take name and the same camera format. A matched range of 0000–0200 needs `--stop 201` on the final render batch and `assemble.py alternate --match full --stop 201 --audit` to check it without encoding.

The take stores source hashes in `sources.json` and the camera position, orientation, field of view and flight distance in `track-*.json`. Assembly checks unique PNGs and their checksums, the selected frame range and exact camera registration against the supplied reference. An alternate pass shares the camera and sampling settings of the full take. Unless you choose `--audit`, assembly also writes a silent H.264 master in Rec. 709 and verifies its dimensions, duration, frame count, cadence and colour signalling. Review checks the decoded stream for repeated frames.

## Edit and timing

Both configurations use a common frame index. A frame is exactly 1/24 second. The full take spans 0000–0431.

| Frame | Seconds | Cue |
|---:|---:|---|
| 0 | 0.000 | Elevated three-quarter view. The bow points to lower left. |
| 84 | 3.500 | Enter broadside with room above and below the hull. |
| 146 | 6.083 | Suggested cut between the three-opening and six-opening hulls. |
| 196 | 8.167 | Leave the side profile after 113 frames. |
| 250 | 10.417 | Sun and tallest spire align. |
| 287 | 11.958 | The drives begin to brighten. |
| 298 | 12.417 | The ship accelerates while the camera coasts. |
| 306 | 12.750 | Brief peak in the emission from the seven apertures. |
| 332 | 13.833 | Exhaust reaches its sustained length. |
| 431 | 17.958 | Last frame. |

The landscape profile holds for 4.7 seconds with over a quarter of the image clear above and below the hull. The portrait rail starts from a higher angle, follows a rising diagonal of about 65° and levels off behind the drives. Its angle of view, camera position and bank are keyed independently. Both rails sample the same flight times.

## Mechanics

The camera orbits in a local frame with +Z forward and +Y up. Keyed quantities in `camera.js` are frame, angle from the stern, horizontal range, eye elevation, axial aim, vertical aim, vertical field of view and roll. The spar tips, cabin windows, aperture placement and all other geometry come from the selected Greenware GLB.

Orbital travel and vehicle acceleration are separate. The camera and vessel initially move together at 3.42 km/s. A smooth 1.10-second rise in acceleration drives the vessel away. Integrating that curve twice gives a distance in metres, used both for the camera's position relative to the vehicle and for the planet-relative path of the vessel. The camera sees different motion from the lower ocean, the raised clouds and the distant stars.

Seven light volumes sit at the GLB's engine outlets. The renderer integrates the luminous gas along the sightline, stopping at the first surface in the multisampled depth buffer. Two cool lights illuminate the nearby crown. A high dynamic range sky reflection, soft highlights and a short shutter preserve the fine metalwork. The images contain the vessel and planet only.
