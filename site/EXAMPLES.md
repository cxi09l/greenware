# Reviewing the example library

The home navigation opens `/examples/`. Scene cards open the hosted experience when one exists. The setting link inspects only the editable workshop. The individual asset tab has its own address at `/examples/#assets`. The current pass counts what the inspector renders. Switching to wireframe reports lines. Hidden parts, shadows in other players and host dressing are outside these figures.

## Local staging

1. Build the entries from the sibling example index using Greenware. Supply an output folder containing the named scene bundles with their assets and standalone bundles. Stage the existing reviewed showcase models, identity files and stills as usual.
2. Supply reviewed JPEGs named for the bundle key, or the parent key and the component separated by a hyphen. The dock, vault, tides and aurelian keys reuse the showcase models. Use mid-gray behind individual objects.
3. From the site directory run `node scripts/stage-examples.mjs <bundles> <posters>`. The script follows the index and copies only named media and the listed Python programs. The display copy spaces out matrix multiplication in the pump workshop. The validator verifies the original operators and all other source bytes after normalizing line endings.
4. Run `npm test`, `npm run build` and `npm run check:release` with the same switches. The delivery check compares the complete file list, source inventory and media hashes. No publishing step is needed.

## Optional private review

Only a private non-indexable preview may enable `GREENWARE_LOCAL_STUDIES=1`. This requires a separately prepared, ignored `public/library/studies.json` with entries, source files and media including the Dove Wash dry and runoff bundles, bridge and motorcycle. Large models use ordered binary chunks below the delivery size limit. The release checker rejects this preview. The preview must stay local. Keep all studies, renders and the staging manifest out of source control.

Use W and S to accelerate and brake, A and D to steer, E to dismount or ride near the bike, and R to turn. Walking follows the ground outside the deck and uses drag to look. Bike returns to the parked vehicle. Vista returns to the original composition. The route repeats mirrored 40 metre terrain strips with a bridge every fourth crossing. Its controls are a scene review aid. No rider simulation or vehicle collision model is included.

## Reviewed workshop build

Set `GREENWARE_SITE_WORKSHOPS=1` for the reviewed collection. Leave `GREENWARE_LOCAL_STUDIES` unset. The reviewed build reads only `public/library/workshops.json` and the individual files it names. The file and media are supplied by local staging. The committed lock records the exact manifest digest, 45 source digests, four remix records, 38 complete model hashes including runoff, and all media digests. Treat a changed digest as a new source review. Never populate this list by walking an output directory.

This collection adds Dove Wash, the night market, the harbor rescue station, the field festival and Clementine Lane. Inspecting an entry shows its workshop credits. For the festival, the source selector includes the final attribution files alongside the edited programs. The new work carries no additional art dedication.

Run the normal checks with matching switches. Verify the fourth feature opens the ride, models mode leaves three showcase downloads, the examples page has 11 scenes and 96 assets, and all four remix records open. The release check rejects a private manifest even when a reviewed collection is present. The original catalog remains available without either switch.
