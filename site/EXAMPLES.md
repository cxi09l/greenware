# Reviewing the example library

`/examples/` lists every example. `/gallery/` is its polished part: the five scenes and their assets, chosen in `src/collections.ts`. Both pages share one script, and everything in the gallery is also an example. To retire an example, remove its folder and its index entry. Scene cards open the hosted experience when one exists. The setting link inspects only the editable workshop. The individual asset tab has its own address at `/examples/#assets`. The current pass counts what the inspector renders. Switching to wireframe reports lines. Hidden parts, shadows in other players and host dressing are outside these figures.

## Local staging

1. Build the entries from the sibling example index using Greenware. Supply an output folder containing the named scene bundles with their assets and standalone bundles. Stage the existing reviewed showcase models, identity files and stills as usual.
2. Supply reviewed JPEGs named for the bundle key, or the parent key and the component separated by a hyphen. The dock, vault, tides and aurelian keys reuse the showcase models. Use mid-gray behind individual objects.
3. From the site directory run `node scripts/stage-examples.mjs <bundles> <posters>`. The script follows the index and copies only named media and the listed Python programs. The display copy spaces out matrix multiplication in the pump workshop. The validator verifies the original operators and all other source bytes after normalizing line endings.
4. Stage Saltline as described below.
5. Run `npm test`, `npm run build` and `npm run check:release` with the same switches. The delivery check compares the complete file list, source inventory and media hashes. No publishing step is needed.

## Saltline

`/saltline/` plays the town with its two characters. Its code is in `src/saltline`, with cloth, soft tissue and muscle on WebGPU. Without WebGPU it plays skeletal motion alone. The key poses are in `scripts/saltline/motion`. After changing one, run `node scripts/saltline/motion/compile.ts`.

Build the scene and both characters with `{"detail":"web"}`, then pack them and stage everything with the gallery's GLBs and reviewed JPEGs:

```sh
python ../examples/saltline/pack.py out/saltline/saltline.scene.glb .local/saltline/saltline.glb.gz
python scripts/saltline/pack_cast.py out/redline/redline.glb .local/saltline/cast/redline.glb
python scripts/saltline/pack_cast.py out/afterglow/afterglow.glb .local/saltline/cast/afterglow.glb
node scripts/stage-saltline.mjs .local/saltline/saltline.glb.gz .local/saltline/cast .local/saltline/gallery
```

The gallery folder holds a GLB and a JPEG for each program, named for it, such as `lamp.glb` and `lamp.jpg`. Take each GLB from its bundle, using the fullest variant that the scene built, and draw the picture from that same file with `greenware picture --bundle <asset> --views <camera> --name exhibit`. Crop it to the `rectangle` in `exhibit.cameras.json` and save it 960 pixels wide at JPEG quality 86.

Run it after `stage-examples.mjs`, which rewrites the library index. Gallery downloads are stored with 16-bit colours, skin weights and indices and without the unused second UV set, so the whole town fits one file. The two clothing modules hold mesh data, so the page links to them instead of showing them. The movement tests in `scripts/saltline/test` need the staged models and are skipped without them.

On a touch screen the left thumb walks, and runs at the rim. The right thumb punches, kicks, blocks, jumps and dodges, and repeated taps chain. A drag elsewhere looks around. The Menu button holds the character, camera and physics choices.

## Optional private review

Only a private non-indexable preview may enable `GREENWARE_LOCAL_STUDIES=1`. This requires a separately prepared, ignored `public/library/studies.json` with entries, source files and media including the Dove Wash dry and runoff bundles, bridge and motorcycle. Large models use ordered binary chunks below the delivery size limit. The release checker rejects this preview. The preview must stay local. Keep all studies, renders and the staging manifest out of source control.

The ride loads a packed copy of the ground instead of the reviewed bundle. After the bundle changes, run `python scripts/wash_textures.py .local/wash` and then `node scripts/pack-wash.mjs .local/wash` from the site directory. The first needs Pillow and NumPy. The rock and gravel in it are already reduced to the surface the ride draws.

On a touch screen the left thumb steers or walks, the right thumb works the throttle and brake, and a drag elsewhere looks around. Phones draw fewer leaves on distant trees, a lighter rock surface and mirrors only while they are on screen. The picture's sharpness follows the frame rate.

Use W and S to accelerate and brake, A and D to steer, E to dismount or ride near the bike, and R to turn. Walking follows the ground outside the deck and uses drag to look. Bike returns to the parked vehicle. Vista returns to the original composition. The route repeats mirrored 40 metre terrain strips with a bridge every fourth crossing. Its controls are a scene review aid. No rider simulation or vehicle collision model is included.

## Reviewed workshop build

Set `GREENWARE_SITE_WORKSHOPS=1` for the reviewed collection. Leave `GREENWARE_LOCAL_STUDIES` unset. The reviewed build reads only `public/library/workshops.json` and the individual files it names. The file and media are supplied by local staging. The committed lock records the exact manifest digest, 45 source digests, four remix records, 38 complete model hashes including runoff, and all media digests. Treat a changed digest as a new source review. Never populate this list by walking an output directory.

Dove Wash is also in the example library as `example:dove`, with its programs in `examples/dove`. The page joins each reviewed entry to its library row and older links still open. This collection adds Dove Wash, the night market, the harbor rescue station, the field festival and Clementine Lane. Inspecting an entry shows its workshop credits. For the festival, the source selector includes the final attribution files alongside the edited programs. The new work carries no additional art dedication.

Run the normal checks with matching switches. Verify the fourth feature opens Saltline and the fifth the ride, models mode leaves three showcase downloads, the gallery has 5 scenes and 77 assets, the examples page has 12 scenes and 130 assets, and all four remix records open. The release check rejects a private manifest even when a reviewed collection is present. The original catalog remains available without either switch.
