# Greenware in Roblox Studio

Choose the **editable** route for a local asset you can save, restore and revise.
Start in a new unpublished place on Windows with Studio installed and signed in.
No asset upload or public experience is needed.

| Goal | Command from the checkout | What to expect |
|---|---|---|
| Revise the same model | `greenware roblox --bundle out/box --editable --run` | A checked model, Luau script, every level and a restore helper |
| Compare its geometry | `greenware matrix --bundle out/box --engines roblox three godot` | Studio mesh raycasts at rest and comparison pictures |
| Inspect one static level | `greenware roblox --bundle out/frame --level 0 --run` | A session-only preview of the selected level |
| Prepare without starting Studio | Omit `--run` on either `roblox` command | A local script, ready for inspection |

The [example below](#revise-a-model-in-an-unpublished-local-place) builds the box.
Set `GREENWARE_ROBLOX` to the Studio executable to choose a specific installation.
For the other targets see [engine setup](../../docs/engines.md).

**After reopening a saved place, restore the mesh contents.** The saved model contains
the data and helper. Studio can reopen the instances without their in-memory surfaces.
This workflow does not provide hosted meshes for published games.

## Revise a model in an unpublished local place

Choose the Studio target when making the workspace. In an existing workspace, include every other
target you still want in `greenware targets --use roblox three godot`. The MCP server offers the
Studio operation only for a declared Studio target. These commands work from the checkout.

```powershell
.venv/Scripts/greenware build --program tests/programs/box.gw.py
$first = .venv/Scripts/greenware roblox --bundle out/box --editable --run --json | ConvertFrom-Json
Get-Content -Raw -LiteralPath $first.script | Set-Clipboard
```

In a blank local place, paste into the Studio Command Bar and run once. The script creates a Model.
Alternatively insert the returned local `.rbxm` under Workspace and run the restore line below.
Use either route for the first copy. A new script finds a single earlier placement by its
`GreenwareAsset` attribute, even if you renamed it. Keep the generated ModuleScript and
`GreenwareData` with that model. Never run a script or require a model from an untrusted source.

Move the model. Rename or tint a MeshPart, add a game object that refers to it, then save locally.
After opening the file again, rebuild its in-memory meshes in the existing instances. Use your
model's path if you moved or renamed it.

```lua
local m = workspace.box
local gw = require(m.Greenware)
gw.restore(m)
```

Studio can reopen a saved place without its in-memory mesh contents. The saved data holds the
geometry, rig, settings, values and revision with a content digest. Restore is explicit. It does
not turn the meshes into online assets or make them available to a published game. Save a local
copy before a revision. To try a wider box, run these commands, then paste the new script in
the Command Bar with the original place open.

```powershell
.venv/Scripts/greenware build --program tests/programs/box.gw.py --params '{"width":0.7}'
$next = .venv/Scripts/greenware roblox --bundle out/box --editable --json | ConvertFrom-Json
Get-Content -Raw -LiteralPath $next.script | Set-Clipboard
```

The SDK uses `roblox(bundle="out/box", editable=True, run=True)`. MCP accepts the same arguments.
Every level is included. Counts add all levels together. Omit `run` to write the script alone.
With `run`, a disposable editor process checks every level and returns the model and receipt in
a new directory. This process never opens the game's place.

An update checks the candidate off to the side. Its generated hierarchy, part keys (level, moving
node, outfit and material), rig names, and joint travel must fit the existing placement.
The existing Model and MeshParts keep their identity. A changed key, missing generated object,
edited helper, changed live geometry, changed joint limits or moving axis, incompatible travel or damaged data
stops the update. A live vertex or UV edit exists only in memory. Copy it into your source
before closing Studio. Restore uses the saved Greenware data when the mesh is empty.
Keep the old placement and import the revision in a blank local place to reconcile those changes. With several placements,
replace the final `GW.import(payload, source)` in the prepared script with
`GW.import(payload, source, workspace.MyBox)` to choose one.

Repeated motion uses the original pivots and the current joint values to track the
authored pose. This keeps a game offset on a rolling wheel separate from steering
and rotation. Leave the moving attachment's axis intact. A changed axis stops
motion on that joint and stops a revision before either changes the placement.
An older saved helper retains its original behaviour. Keep that model when trying
the updated helper in a separate place.

### Prepare a large mesh or a finely weighted rig

The default importer refuses a mesh over 20,000 triangles or 60,000 vertices.
It also checks Studio's skin weights against the supplied values. A local Studio
build can return whole 255ths for a source rig painted in 16 bits. Rounding
each share separately can leave a vertex with less than its full weight.

The following optional Python helpers ship in the Greenware wheel. Use an
existing bundle, such as `out/field/surveyor` from the Surveyor example.
Keep the original bundle. Start in a fresh review directory.

```python
import json
from pathlib import Path
from greenware.bundle.read import open_bundle
from greenware.ops.roblox_adapt import split_plan, snap_skin, restore_skin

review = Path("studio-review")
review.mkdir()
with open_bundle(Path("out/field/surveyor"), runtime=True) as bundle:
    plan, pieces = split_plan(bundle)

counts = {row["source"]: row["count"] for row in pieces.values()}
print(counts)
converted, undo = snap_skin(plan)
for key, part in undo["parts"].items():
    print(key, part["changed"], part["zeroed"], part["max_error"])
assert restore_skin(converted, undo) == plan
for name, data in (("counts", counts), ("pieces", pieces), ("plan", converted), ("undo", undo)):
    (review / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
```

* **Splitting** keeps face order, weights, maps, roles and outfit slots.
  `pieces` gives each local vertex's original index in `vertices` and
  the original face interval `[start, stop)`. Both start at zero.
  The cut repeats shared boundary vertices. Each piece adds a MeshPart and
  each skinned piece adds a copy of the bone hierarchy. Check the cuts,
  seams and cost. The 2,048 stud limit per axis still applies.
* **Revising** works best with fixed counts. Pass the saved dictionary as
  `split_plan(bundle, counts=counts)` on later builds. Keys use
  `level/node/slot/material`, with missing fields empty. Each split key has
  a suffix such as `/piece_1`. Use the key to find a specific piece since
  they share a material name. Too few or too many pieces for the new face
  count stops preparation. Changed face order can move a local edit to a
  different surface even with stable counts. Compare before replacing.
* **Weight conversion** is optional. Use `plan` directly when you need only
  the split. Each converted vertex shares 255 units across its original
  influences. Larger fractional remainders win, then lower joint indices.
  Inspect each part's changed vertex count, zeroed influence count and
  largest absolute coefficient change. Small influences can disappear.
  Check bends and contact in representative poses. The native receipt compares
  the converted weights at the original strict tolerance. It cannot establish
  the visual error of the conversion.

After review, use the installed local Studio CLI on Windows with a blank
unpublished place. The following step writes a local model and a checked
receipt to a new directory. Keep both with the conversion records.

```python
from greenware.ops.roblox_native import observe

native = review / "native"
native.mkdir()
receipt, checks = observe(converted, native)
print(checks)
```

Use the restore procedure above after inserting the resulting `asset.rbxm`.
To compare a later revision, obtain its local update script from
`greenware.ops.roblox_asset.importer(converted)`. To undo the Python
conversion, read `plan.json` and `undo.json` with `json.loads` and call
`restore_skin`. It checks both plan digests. This returns the original
split plan. It leaves the Studio place alone. The standard SDK, CLI and
MCP operations keep their existing precision and mesh limits.

### Solid lamps and signs

In an editable model, a solid opaque emitter uses the native Neon material.
Greenware adds the emitted colour to the base in linear light under unit
illumination and compresses it into one display tint. A zero strength returns
the part to its ordinary surface. You can override the finish or colour in
the game. Greenware retains each edit even if a later revision temporarily
matches it. Restore the last generated value to follow new revisions again.
Add a project light if the lamp should illuminate its surroundings.

An emitter with a texture, vertex paint or transparency keeps its base finish and
reports the missing glow. The single-level preview omits glow. Studio mesh
comparisons use the live Neon tint and cannot measure bloom or light spill.

### Use the imported data

All examples use the module of the current model, as in the restore example.

| Use | Local helper or data |
|---|---|
| Project finish | Put a sample BasePart named by role under `ReplicatedStorage.GreenwareRoles` before import. The part supplies material, variant, colour and transparency. Two-sided roles end in `_TwoSided`. |
| Switch levels | `gw.level(m, 1)` chooses level 1. `gw.choose(m, distanceInStuds, viewportHeight, verticalFovDegrees)` chooses by projected detail. In a rendering client `gw.watch(m)` returns a connection to disconnect when done. |
| Motion | `gw.move(m, "arm", 30)` on the bracket sets a hinge in degrees. Slides take metres. These are anchored kinematic parts with native constraints for limits, without physics drives. |
| Attachments | `gw.socket(m, "socket_tip")` returns a world frame, including a parent bone's current transformation on a rig. |
| Rig | `gw.pose(m, "arm_l", CFrame.Angles(.58, 0, .2))` on the character updates matching bones. The rig carries bind frames and influences. Author clip playback in the project. |
| Collision | Box, cylinder with two round caps, or convex MeshPart. Greenware collision is invisible. The visual parts have collision off. |
| Gameplay | `gw.gameplayJSON(m)` returns the saved surface names by group, mass in kilograms and project data as a JSON string. Read once after each import. The game decides how to use them. |
| Vertex data | `gw.values(m, meshPart)` reads named arrays from the saved data in vertex order. These are available to local code. They do not run as shaders. |

For the [Pipit truck](../../examples/pipit/README.md), read the usable load floor in
metres and the surface to use for loading sounds.

```lua
local truck = workspace.pipit
local api = require(truck.Greenware)
local raw = api.gameplayJSON(truck)
local data = game:GetService("HttpService"):JSONDecode(raw)
print(data.project.mail.load_area_m[2], data.surface.tray)
```

Use the raw string when handing data on. Luau tables can lose nulls, large integers
and the difference between an empty object and an empty list. The receipt verifies
the saved text with `gameplay_sha256`. A skipped `project:mail` means the importer
keeps the namespace for the game to interpret. Older helpers lack this reader. Keep the old
placement and import the new version in a separate local place.

UV0, base tint, opacity, face normals, vertex paint and the two-sided flag are included.
Full PBR, live shader behaviours and authored clip playback are omitted.
Use individual assets from a scene. Keep the originals for other targets.
A bundle with multiple damage states is refused. Build the parts of one state without
`damage=` to inspect that version. Use `--editable` for a skinned model.


### Bring lettering and painted surfaces into Studio

Use `--editable` for opaque base colour maps. The [Pipit](../../examples/pipit/README.md)
truck uses the same image for its door badges and both number plates at every level.
Change the fleet number, import the revision and read the plate. A change to a project
field alone would leave the old lettering in place.

```powershell
greenware build --program examples/pipit/pipit.gw.py --params '{"fleet":7}' --out studies
greenware matrix --bundle studies/pipit --engines three godot roblox
greenware roblox --bundle studies/pipit --editable --run
```

The importer uses a local
[EditableImage](https://create.roblox.com/docs/reference/engine/classes/EditableImage)
linked to [MeshPart.TextureContent](https://create.roblox.com/docs/reference/engine/classes/MeshPart#TextureContent).
The receipt checks the dimensions and SHA-256 of the live RGBA pixels. Identical maps
share one image within the model. Opaque surfaces ignore unused alpha in the atlas.
The image stays inside the saved data. Call `gw.restore(m)` after reopening.

- Keep each side at or below 2,048 pixels. The importer lists larger images and maps
  on masked or blended materials in the omissions. Supply an opaque variant or a
  project material. Metallic and roughness maps stay with the original asset.
- A project material sample takes priority over the generated image. A project
  texture URI survives a replacement. Editing pixels inside the generated image
  stops the update so you can keep that placement. Save local edits independently
  before closing Studio. Reopening reconstructs the original generated pixels.
- To deliberately remove a generated map, set the part's `TextureContent` to
  `Content.none` and run `gw.restore(m)` while its mesh is still live, **before
  saving**. This records the clear. Studio otherwise forgets both links when
  closing. The returned `base_map_source` identifies generated, project and
  cleared surfaces. Only generated maps report a pixel digest.
- The single-level preview uses the base tint only. Use the editable route for maps.

### Compare a loaded Studio model

```powershell
.venv/Scripts/greenware matrix --bundle out/box --engines roblox three godot
```

Name `roblox` explicitly. The automatic list remains the declared GLB readers. Studio receives the
verified asset data. It hashes the decoded saved payload itself. The receipt identifies the
source GLB hashes and shows the payload hash separately, without claiming that Studio read GLB
files. It measures signed bounds, per-corner normals and UV0, vertex positions, material names,
joint endpoints, attachments, collider dimensions, weights and the actual switches.

For a successful comparison, read each Studio report's `checks.studio_shutdown` in the
matrix JSON. It lists `attempts`, `retry_reasons` and `exit_wait_seconds` in attempt order.
Each wait starts after the script finishes and excludes output verification and forced cleanup.
If the first editor times out during shutdown or exits with a breakpoint after producing
verified output, Greenware discards that output. It can try one fresh place within the
original deadline. A normal run has one wait and an empty list of retry reasons.

Studio casts parallel rays into the live MeshParts with
[EditableMesh:RaycastLocal](https://create.roblox.com/docs/reference/engine/classes/EditableMesh#RaycastLocal).
For a single-sided part each sample continues past a backface to find the first visible
surface in that same mesh. Two-sided parts use the first hit. A stalled ray or 64 consecutive
backfaces on one part stop the check with an error. Very closely spaced surfaces within one
ten-millionth of the ray length may be skipped.
It uses their transforms, linked mesh surfaces, live image pixels, UV0, paint, normals and opacity with the sheet's
sun and sky. Studio samples four positions per pixel so narrow trim and leaf edges
appear in the comparison. The light model assumes a nonmetallic surface with
roughness 0.5 for highlights. It cannot check an authored roughness or metal map.
A matte surface can lose enough saturation to make hue unreliable. If only hue
fails, Greenware can warn and pass after verifying the plain opaque SmoothPlastic
tint in Studio and redrawing the same material with roughness 0.5. Both readings
must be nearly grey and differ by at most four steps per channel out of 255.
See `checks.smooth_plastic` for the exception and `checks.pictures` for the
original measurements. This excludes textures, vertex paint, metals, project
materials and transparency.
This gives an orthographic geometry and colour check in Studio even when the viewport
stops drawing. Each image needs a complete pixel buffer and measured hits.
The front, right and top use the same tolerances as the other engines. Each additional level
is measured against the front-view outlines. The diagnostic shows the nearest surface and its
opacity. The editor's lighting, layered transparency and game shaders are outside this check.
The viewport capture helper below is a separate check that needs a drawing editor.

A successful comparison proves the loaded surfaces at rest. It does not exercise posed
deformation, clip playback, dynamic joint simulation or the editor's viewport shading.
During the local Windows checks the viewport could report 1 × 1 with no rendered frames.
Treat that as an unavailable viewport capture. Inspect a restored model in a drawing
session before judging its appearance.

## Import and check a single preview level from the CLI

With Studio installed and signed in, run these commands from the Greenware checkout on Windows.

```powershell
.venv/Scripts/greenware build --program tests/programs/frame.gw.py
.venv/Scripts/greenware roblox --bundle out/frame --run
```

Greenware locates the editor and calls Studio's documented CLI with `--task RunScript`,
`--localPlaceFile`, `--runScriptFile`, `--outputFile` and `--quitAfterExecution`. Each run gets a fresh
unpublished place and a new output file. The result gives the editor version and the checked native
receipt under the bundle's `roblox/` folder. To select a particular editor, set `GREENWARE_ROBLOX` or
add a `roblox` executable to `engines.local.json`. Windows uses its Studio installation registration
by default. [Studio CLI](https://create.roblox.com/docs/studio/cli)

Greenware verifies the bundle and records its generation and selected GLB digest when it prepares
the script. Studio runs that self-contained revision and returns its identifiers alongside native
measurements. A later build can replace the source bundle while the earlier script is running.
The receipt continues to identify the revision actually previewed. The CLI waits up to 120 seconds
for the Studio process.

Before saving the receipt, Greenware recomputes the signed bounds of every primitive and of the
whole model from the selected level's rest-pose vertices. It compares those bounds, the overall size,
material roles and mesh counts against Studio's measurements. It also checks the maximum position,
normal and UV0 errors reported by Studio. A marker reflected onto the wrong side of the model fails
even when its dimensions and triangle count match.

## View the result in an open Studio session

Omit `--run` to prepare just the script. Open an unpublished local place. Copy the script to the
clipboard with PowerShell.

```powershell
$preview = .venv/Scripts/greenware roblox --bundle out/frame --json | ConvertFrom-Json
Get-Content -Raw -LiteralPath $preview.script | Set-Clipboard
```

In Studio, paste it into the **Command Bar** and run it. Select **frame** in Explorer and press **F**
to focus the camera. Studio's Output window prints a line beginning with `GREENWARE_ROBLOX_RECEIPT`.
A failed check reports the error before the model enters Workspace. A second import with the same
name asks for the existing model to be moved or renamed. Rename it to compare two revisions.

The SDK exposes `greenware.roblox(bundle="out/frame", level=0, run=True)`. Greenware's MCP server
exposes `roblox` with those same arguments. Set `level` to the index of a far level to inspect it separately. The returned script path
includes a digest, so old revisions can be reopened. The operation reads the verified sidecar and GLB
through the ordinary bundle reader. It does not execute the bundled Python program.

## What the single-level preview carries

| Bundle data | Studio preview |
|---|---|
| Indexed triangles, normals and UV0 | One EditableMesh per primitive, linked to a MeshPart. Studio reads back face order, positions, normals and UV0. |
| Metres and axes | One stud is 0.28 m. Program `(x, y, z)` becomes Studio `(x, z, -y) / 0.28`. The program's front points toward Studio +Z. An identity CFrame looks toward −Z. |
| Materials | Each part carries its material role, base tint, opacity and two-sided setting. A single local SmoothPlastic material provides the preview surface. |
| Moving nodes | Child geometry is drawn in its authored rest pose. Joints and attachments are listed as omissions when present. |
| Additional levels and sidecar data | Each level can be imported individually. The result reports omitted switches, named vertex values, behaviours and gameplay data when present. |

Preparation checks each primitive against 60,000 vertices, 20,000 triangles and a 2,048-stud axis
extent per MeshPart. The Studio script uses in-memory content. It makes no asset upload or HTTP
request. The geometry lives for the Studio session. Use the editable option above for collision, project finishes and saved-place updates.
[Roblox physical units](https://create.roblox.com/docs/physics/units) ·
[EditableMesh](https://create.roblox.com/docs/reference/engine/classes/EditableMesh) ·
[BasePart.Size](https://create.roblox.com/docs/reference/engine/classes/BasePart#Size)

## Running the native check

The checkout includes a smoke test for the asymmetric frame. Set `$studio` to the installed production
`RobloxStudioBeta.exe`, then run the following command. The probe opens a disposable local place,
checks four material roles, the signed bounds of all four markers, all 48 triangles and the source
generation and GLB digest. It writes the receipt only after a fresh Studio run meets those expectations.

```powershell
.venv/Scripts/python importers/greenware-roblox/verify.py --studio $studio --evidence out/roblox-frame.json
```

Studio's documented `RunScript` task also accepts the prepared Luau script directly. To leave an
interactive Studio session open, omit `--quitAfterExecution`.
[Studio CLI](https://create.roblox.com/docs/studio/cli)

With a drawing viewport, to capture a native picture from the checkout, use the script path printed by Greenware.
The helper opens its own local place, frames the Model and reads a square crop from Studio.
It checks the native receipt format for that capture and writes the PNG. Keep the prepared script
with the picture when later work needs to reproduce the view.

```powershell
$preview = .venv/Scripts/greenware roblox --bundle out/frame --json | ConvertFrom-Json
.venv/Scripts/python importers/greenware-roblox/capture.py --script $preview.script --picture out/frame.studio.png
```

The Windows Studio qualification includes a four-part frame, a two-sided plant, a jointed bracket at
rest, and separately selected near and far meshes from the potted fixture. The planar probe checks a
failed import, a successful retry and a duplicate name against the scene. Its Luau source appends to
the adapter in an empty place.

## How Roblox fits the existing importers

Greenware uses the Studio CLI for repeatable imports and checks against a known local place.
Roblox's optional Studio MCP server connects to a running editor through local standard input/output.
It fits interactive tasks such as inspecting Explorer or trying a change in an open place.
Roblox's Open Cloud asset APIs create or update hosted assets and are a separate workflow.
[Studio MCP](https://create.roblox.com/docs/studio/mcp) · [Open Cloud assets](https://create.roblox.com/docs/cloud/guides/usage-assets)

The other five adapters already read the bundle, preserve engine-specific data and send native
receipts and pictures to the matrix. This adapter shares the bundle reader, node transforms and
operation registry. Its Luau source ships inside the Python package, including the wheel.
[Studio adapter](../../src/greenware/ops/roblox_import.luau) ·
[Python operation](../../src/greenware/ops/roblox.py)

Studio's File → Import supports GLB and can split a glTF mesh into a Model containing one MeshPart
per primitive. Its **Upload to Roblox** setting governs inventory creation. The preview route above
uses `AssetService:CreateEditableMesh()`, `Content.fromObject(mesh)` and
`AssetService:CreateMeshPartAsync()` for local meshes. Studio's installed API dump marks its file
import session entry points `RobloxScriptSecurity`. They are internal to Studio. The CLI runner uses
the public mesh constructors. [Studio Importer](https://create.roblox.com/docs/studio/importer) ·
[Roblox meshes](https://create.roblox.com/docs/parts/meshes) · [AssetService](https://create.roblox.com/docs/reference/engine/classes/AssetService)

## Check the grid before opening Studio

Run `greenware measure --bundle out/tile --studs` to read the rest bounds and socket
positions in Studio XYZ. Positive Y points up and positive Z points toward the front.
Each stud represents 0.28 metres. Rotation entries follow the position in row-major
order. Box axes and capsule directions are unit vectors. Hulls report bounds.
The ordinary measurement and the files on disk keep their original units.

Save these constraints as `tile.json` and run
`greenware measure --bundle out/tile --studs --grid @tile.json --json`.
In Python and MCP pass the decoded object as `grid` to `measure`.

```json
{
  "footprint": {"x": [-2, 2], "z": [-2, 2], "step": 1},
  "planes": {"top": {"at": 0.25, "step": 0.25}},
  "sockets": {"grip": {"at": [0, 0.25, 0], "step": 0.25}},
  "tolerance": 0.0001
}
```

The footprint checks the declared X and Z edges on the given grid and reports visible
overhang separately. Plane names are left, right, bottom, top, front and back. Plane and
socket rules accept a grid spacing (`step`), an expected coordinate (`at`) or both.
All grids start at zero. Read `grid.ok` and the signed offsets for failures. Tolerance
defaults to 0.0001 studs. A valid measurement can describe a failed constraint.
Use a separate call for gaps, contacts or a compact report.

## Prototype rigid props in unpublished local Play

`greenware roblox --bundle out/box --rojo` writes one server ModuleScript to
`out/box/roblox/rojo.luau`. The equivalent Python and MCP argument is `rojo=True`.
Keep the returned `rojo_sha256` with your build manifest. Repeating the command
reuses identical output. Regeneration refuses a module with edited contents.

Map the module under ServerStorage in your Rojo project.

```json
{
  "name": "Props",
  "tree": {
    "$className": "DataModel",
    "ServerStorage": {
      "$className": "ServerStorage",
      "Box": {"$path": "out/box/roblox/rojo.luau"}
    }
  }
}
```

Use a server script in an unpublished local Play session. The module checks the
embedded data digest and constructs one prototype on first use. Clone before
parenting or placing it. Level changes and rigid joint movements are explicit.

```luau
local prop = require(game:GetService("ServerStorage").Box)
local item = prop.clone()
item:PivotTo(CFrame.new(0, 3, 0))
item.Parent = workspace
```

This experimental path depends on session mesh content support. It creates
temporary meshes on the server and asks Studio to bind session content before
releasing the editables. It never uploads assets. Check client visibility in
your own local session. The module is limited to 195,000 UTF-8 bytes including
loader and data. Use rigid geometry with solid colours or vertex paint.
Named vertex values and gameplay metadata such as mass and surface are unavailable in
the local Play API. Sockets, authored joints and collision shapes stay on the model.
Use `--editable` instead for rigs, base maps and in-place Studio revisions.
A new local Play session picks up a regenerated module.
