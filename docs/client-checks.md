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

Use `brief=True` in Python or `"brief": true` in MCP. The response includes counts, selected fields from sample rows, omitted row counts and the next step. Scene samples identify assets by source and placements by name and node. Measurement samples prefer failed targets. The count of missed targets includes failures outside the sample. Omit the flag for standard results. Ask for one exact ID to see its full contract or add `--detail full` to a measurement to see all rows. A brief measurement still performs the checks.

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

## Locate a problem before a mesh builds

Save the positions and indices of one mesh in a JSON file. Use the same zero-based triangle order as the program.

```json
{"positions":[[0,0,0],[1,0,0],[0,1,0],[0,-1,0]],"indices":[[0,1,2],[0,1,3]]}
```

Run `greenware mesh-view --path mesh.json --out inspect.png`. These two triangles traverse the same edge in the same direction. Inspect both before changing either. The command reports sample rows and draws front, side and top wireframes, including hidden edges. Omit `--out` for text only. It never overwrites an existing file.

The input limit is 2 MB and 10,000 triangles. The check reports zero-area faces first, then samples edge defects and intersections. An open boundary can be intentional on a sheet. A Boolean operand must be closed. If a modifier has changed the triangle order, use the drawn coordinates to find the region instead of assuming the source row is unchanged.
