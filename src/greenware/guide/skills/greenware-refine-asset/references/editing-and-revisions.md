# Editing and Revision Safety

## Reading a program

`source(program)`, with no `find` and no `line`, returns the whole program up to 64,000 characters; a longer one
gives its first lines and the line to read on from. `source(program, find=..., line=..., around=...)` returns at most
200 lines around each match or line. Each answer has the exact 64-hex `source` id that `edit(..., base=...)` takes.
`find="def build"` or `find="asset.material"` goes straight to that section of a long program.

## Atomic edits and rollback

- Each replacement is `{"old": "<exact text>", "new": "<replacement>"}`. Each `old` must occur once in the text as
  it then stands, or carry `"all": true`; an ambiguous one is refused before anything is written.
- If the rebuild fails validation, geometry checks or hard targets, the previous text is restored byte for byte and
  the structured error returned.
- Each successful build stores an immutable snapshot under `.greenware/revisions/<source_id>/`.

## Placed-scene compatibility

- **Moving parts:** a group with several movers gives each an explicit `key=`. Renaming an existing `key=`, or the
  group name of a single mover, is a breaking change for scenes that place the asset.
- **Sockets:** `attach("<name>", ...)` names are what `socket_<name>` bindings in Unreal, Unity, Godot and Blender
  hold on to.
- **Materials:** a changed material property or texture pixel changes `output_id` and shows as `MaterialChange` in
  `check()`, with the geometry untouched (`moved == []`).
- **Seeds:** a new random detail takes a new `streams(p.seed)("new_feature")` stream, so the draws of existing
  streams, and the parts made from them, stay as they were.
