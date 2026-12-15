# Local s&box editor check

Greenware’s local s&box editor check (`scripts/sbox/editor.py`) currently requires Windows and
refuses non-Windows hosts (`sbox-cli.exe`). The ModelDoc export itself
(`greenware importers --sbox`) writes plain source files on Windows, macOS and Linux and needs
no editor. Steam lists Windows and Linux for s&box, not macOS.

Use a small static bundle on Windows. The runner creates a **fresh** `game.minimal` project
under `out/sbox/editor-*/`. It opens a visible editor for that project and closes it at the
end of each stage. Leave the disposable scene alone during the run. The CLI discards unsaved
work when it closes an editor it started. The check never takes an existing project as input.
On the first launch after an update, indexing and shader compilation can take several
minutes. The check allows eight minutes for startup and two minutes per request.

From the checkout root in PowerShell 7, use the checkout's environment. Set
`FACEPUNCH_ENGINE` to the folder containing `sbox.exe` or add
`--cli <path-to-sbox-cli.exe>` to the last command. The shipped skill and the `game.minimal`
template can be inspected with `sbox-cli --skill sbox-cli` and `sbox-cli --templates`.

```powershell
$python = ".venv/Scripts/python.exe"
$env:PYTHONPATH = (Resolve-Path src).Path
& $python scripts/one_at_a_time.py --shared $python -m greenware build --program tests/programs/box.gw.py --out out/sbox/a
& $python scripts/one_at_a_time.py --shared $python -m greenware build --program tests/programs/box.gw.py --params '{"width":0.7}' --out out/sbox/b
& $python scripts/one_at_a_time.py $python -m scripts.sbox.editor --bundle out/sbox/a/box --revision out/sbox/b/box
```

For a single multi-material check, build `tests/programs/frame.gw.py` and use
`--bundle out/sbox/a/frame` without a revision. For the offline receipt tests run
`python scripts/one_at_a_time.py --shared python -m pytest tests/test_sbox_runner.py`
in the activated environment.

The editor run prints its `receipt.json` path. Inspect `passed`, `stage` and each generation.
Each stage keeps the source manifest, editor identity, raw model readback and CLI diagnostics.
The project and diagnostics stay local. With a revision the runner also corrupts a private
copy, checks that the refusal left the staged files unchanged and reopens the original
placement in a fresh editor before staging the good revision.

- The runner stages `greenware importers --sbox` into the disposable Assets folder. It
  verifies the editor project in the MCP handshake, checks the live schemas and compiles
  the full-detail VMATs and VMDL. It places one transformed object, overrides its renderer
  with the template's default material and saves the scene.
- `readback.csx` reads the scene object's model, its own material slots and their indexed
  triangles. The check compares those triangles with the original Greenware bundle at rest.
  The OBJ contains glTF axes in inches. ModelDoc maps them to s&box as (Z, X, Y).
  Each face must keep its material,
  winding, normal and first UV coordinates. Bounds and area are measured in model space.
- With a revision, the first editor closes before export. A different editor process
  must find the saved object in the same scene and read back changed bounds. Its GUID,
  VMDL path, position, angles, scale and renderer override must survive. No replacement
  object is spawned in the second session.

This probe covers up to 4,096 full-detail triangles. It checks that every material draw
contributes to the full index buffer exactly once. On the four-material frame, the editor's
level counter reported just 36 indices for 144 in the full buffer. The receipt keeps both
counts. The probe covers refusal before import. It does not measure shading, texture
appearance, attachments, far levels, play mode or recovery from compiler failures. The CLI
and engine APIs used here are described in Facepunch's
[CLI skill](https://github.com/Facepunch/sbox-public/tree/master/engine/Launcher/SboxCli/skills/sbox-cli)
and [model geometry source](https://github.com/Facepunch/sbox-public/blob/master/engine/Sandbox.Engine/Resources/Model/Model.VertexData.cs).
