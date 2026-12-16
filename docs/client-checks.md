# Check a Greenware client

Run these commands with the interpreter your agent will use.

```sh
python -m greenware doctor
python -m greenware doctor --smoke
```

The first command loads the catalog, shows Python, package and launcher paths, and checks whether Greenware can store build records. A missing optional reader is informational. A different scripts directory is a reason to inspect PATH. The check never executes an unknown launcher. Use `python -m greenware` to keep using that Python even when PATH points elsewhere.

The optional smoke check runs CLI discovery, builds a small test asset, verifies the resulting GLB by rebuilding it, and decodes the preview in a temporary folder. Run one smoke check at a time on a machine sharing graphics work. Both commands accept `--json`. Keep the report local or remove machine-specific paths before sharing.

## Start with the short answer

```sh
greenware discover --brief --ids kind:box kind:loft api:material
greenware measure --bundle out/box --brief
```

Use `brief=True` in Python or `"brief": true` in MCP. The response includes counts, whole sample rows, how many rows were omitted and the next step. Measurement samples prefer failed targets. The count of missed targets includes failures outside the sample. Omit the flag for standard results. Ask for one exact ID to see its full contract or add `--detail full` to a measurement to see all rows. A brief measurement still performs the checks.

## Inspect the latest build

For an asset called `box` with a group called `body`, open `out/box/sheet.png` after building. Check several angles before delivering. Create `views.json` containing the following array.

```json
[{"at":"body","from":"front_right","fit":true},{"at":"body","from":"bottom","fit":true}]
```

```sh
greenware picture --bundle out/box --kind orbit --name around
greenware picture --bundle out/box --views '@views.json' --name seams
greenware check --bundle out/box
```

Or use Python.

```python
import json
from pathlib import Path
import greenware as gw

current = gw.build(program="programs/box.gw.py")
views = json.loads(Path("views.json").read_text(encoding="utf-8"))
preview = gw.picture(bundle=current.bundle, views=views, name="seams")
assert preview.bundle_generation == current.bundle_generation
print(*preview.pictures)
```

Open the returned files. Check clearances, openings, material edges and hidden surfaces. After an edit, rebuild and compare the new generation with the preview. Keep the previous camera JSON outside the output folder for a side-by-side review. Replay it using `--cameras`, `--no-follow` and a new name. A passing file check alone cannot judge the silhouette.
