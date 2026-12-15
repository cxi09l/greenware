"""Start an editable program from a verified private revision. Never import its code here."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import tempfile

from pydantic import BaseModel, Field

from greenware.bundle import history
from greenware.bundle.storage import bad_bundle, relative_file
from greenware.errors import GreenwareError
from greenware.ops.export import _credit
from greenware.ops.library import DEFAULT, _apart, _digest, _new, _path, _stored, _writing
from greenware.ops.paths import shown
from greenware.ops.table import operation
from greenware.run import remix as programs


class Remix(BaseModel):
    kind: str
    revision: str
    source: str
    asset: str
    name: str
    copied: bool
    program: str
    merge: str
    authors: list[str]
    licence: str
    inputs: list[str]
    imports: list[str]
    params: dict
    history_note: str | None = Field(default=None, exclude_if=lambda value: value is None)

    def text(self):
        next_step = (f'greenware build --program "{self.program}"'
                     + (" --merge group" if self.merge == "group" else "") if self.copied else
                     "Inspect the fetched source and inputs. If you trust them, repeat remix with --trust to copy them.")
        return (f"{self.asset}  {self.source}\n"
                f"{self.program}  {'copied' if self.copied else 'preview only'}\n"
                f"credit  {', '.join(self.authors) or 'unspecified'}  {self.licence}\n"
                f"inputs  {', '.join(self.inputs)}\nstatic imports  {', '.join(self.imports) or 'none found'}\n"
                "Dynamic imports and runtime behavior need source review. No program was run.\n"
                + (self.history_note + "\n" if self.history_note else "") + next_step)


def _imports(files):
    names = set()
    for name, raw in files.items():
        if not name.lower().endswith((".py", ".pyw")):
            continue
        try:
            tree = ast.parse(raw, filename=name)
        except (SyntaxError, RecursionError, ValueError) as exc:
            raise GreenwareError("BAD_PROGRAM", f"Cannot read {name!r} for review.",
                                 "Obtain a complete UTF-8 program and review it again.") from exc
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                names.add("." * node.level + (node.module or ""))
    return sorted(names)


def _recipe(found):
    """Read the verified source and its exact local files. Scenes carry all placed programs."""
    if hasattr(found, "opened"):
        from greenware.bundle.scene import products, program_name, record_name
        from greenware.ops.scene_ops import script_locks

        scene = found.opened.found
        entry = program_name(scene.scene)
        record = json.loads(scene.held[record_name(scene.scene)])
        inputs = {n: scene.held[n] for n in scene.listed if n not in products(scene.scene)}
        scripts = script_locks(scene, record)
        covered = {n: v for n, v in inputs.items() if n not in scripts}
        recipe = {"source": found.sidecar["source"], "params": record["params"],
                  "assets": [{"recipe": {"source": row["source"]}} for row in record["assets"]]}
        placed = {c.sidecar["source"]: c.history or [history.root(c.sidecar)] for c in found.opened.assets}
        return entry, scene.held[entry], inputs, recipe, covered, placed

    from greenware.ops.check import _verified_recipe

    with tempfile.TemporaryDirectory(prefix="gw-inputs-") as tmp:
        root = Path(tmp)
        entry, params, _, _ = _verified_recipe(found, root)
        inputs = {path.relative_to(root).as_posix(): path.read_bytes()
                  for path in root.rglob("*") if path.is_file() and path != root / entry}
        text = (root / entry).read_bytes()
    return entry, text, inputs, {"source": found.sidecar["source"], "params": params}, inputs, {}


def _unused(dest: Path, name: str):
    """The suggested build writes out/name, even when the new program lives elsewhere."""
    for folder in {dest.parent, _path("programs"), _path("out")}:
        if not folder.is_dir():
            continue
        reserved = {name.casefold(), name.casefold() + ".gw.py", name.casefold() + ".scene.gw.py"}
        for existing in folder.iterdir():
            if existing.name.casefold() in reserved:
                raise GreenwareError("DESTINATION_EXISTS", f"{shown(existing)} already uses the name {name!r}.",
                                     "Choose another name or use a fresh workspace. The existing work is unchanged.")


def _earlier(found, rows):
    """Take the verified bytes while the reviewed generation is still locked."""
    scene = hasattr(found, "opened")
    if scene:
        header = json.loads(found.opened.found.header).get("previous", {})
    else:
        raw = relative_file(found.path, found.sidecar["files"]).read_bytes()
        if _digest(raw) != found.generation:
            raise bad_bundle("the inventory changed while preparing the remix")
        header = json.loads(raw)
    prior = []
    history.history_files(found.path, header, rows, scene=scene, retain=prior)
    # A placed asset can have its own portable edit chain, even when the scene
    # itself has no previous revision. Keep each source with its own credit.
    chains = [(rows, prior)] if prior else []
    if scene:
        for child in found.opened.assets:
            if child.history and len(child.history) > 1:
                chains.extend(_earlier(child, child.history))
    return chains


def _publish(stage, path, parent, text, inputs, recipe, covered, rows, name, placed, prior):
    from greenware.ops import revisions
    from greenware.bundle.ids import normalise_text
    from greenware.bundle.write import _json_bytes

    data = _json_bytes({"greenware": "remix-1", "name": name, "rows": rows, "placed": placed})
    key = _digest(data)
    member = f"remix-{key}.json"
    lock = parent + ".lock"
    previous = programs.member(text)
    # Values come from a verified JSON record. repr emits literals, never unquoted
    # source supplied by the previous author. The visible footer is editable.
    body = (normalise_text(text).rstrip("\n") + "\n\n" + programs.TAG + key + "\n" + programs.CALL
            + "\nPARAMS, build = _greenware_variant(build, globals().get('PARAMS'), "
            + repr(name) + ", " + repr(recipe["params"]) + ")\n")
    written = set()

    def add(filename, raw):
        dest = relative_file(stage, filename)
        if filename.casefold() in written or dest.exists():
            raise bad_bundle(f"the new program conflicts with the saved input {filename!r}")
        written.add(filename.casefold())
        dest.parent.mkdir(exist_ok=True, parents=True)
        with dest.open("xb") as output:
            output.write(raw)

    add(path.name, body.encode("utf8"))
    add(member, data)
    for filename, raw in inputs.items():
        if filename != previous:
            add(path.name + ".lock" if filename == lock else filename, raw)
    # Retain the reviewed parent for an optional export with earlier sources.
    # This does not mark the incoming program as built or trusted.
    for chain, sources in prior:
        for index, (entry, earlier, program, files) in enumerate(sources, 1):
            revisions.store(path.with_name(entry), program, earlier, files, history=history.encode(chain[:index]))
    revisions.store(path.with_name(parent), normalise_text(text), recipe, covered, history=history.encode(rows))


@operation("remix", collection=True, mcp=False)
def remix(revision: str, name: str, *, collection: str = DEFAULT, out: str = "programs",
          trust: bool = False) -> Remix:
    """Inspect a saved revision, then copy its program and inputs under a new name after review.

    The generated footer sets defaults from the saved values, keeping declared ranges. Read them with source --params.

    Args:
        revision: full immutable revision id from save or fetch.
        name: new asset or scene name. Also names its new folder under out.
        collection: private folder containing the reviewed revision.
        out: parent for the new program folder, outside the collection.
        trust: only after inspecting and trusting the program and all its inputs, allow the copy
            into your own programs. The copy never runs code. A later build can run it natively.
    """
    if not history._NAME.fullmatch(name) or re.fullmatch("con|prn|aux|nul|com[1-9]|lpt[1-9]", name, re.I):
        raise GreenwareError("BAD_ARGUMENT", f"{name!r} is not a portable asset name.",
                             "Start with a letter and use at most 64 letters, digits, hyphens or underscores.")
    with _writing():
        root = _path(collection)
        dest = _path(_path(out) / name)
        _apart(dest, root)
        with _stored(root, revision) as (review, found):
            if name.casefold() == found.asset.casefold():
                raise GreenwareError("BAD_ARGUMENT", "A remix needs a different name from its parent.",
                                     "Choose a new asset name, or edit the same asset instead.")
            _unused(dest, name)
            rows = _credit(found, review)
            prior = _earlier(found, rows) if trust else []
            entry, raw, inputs, recipe, covered, placed = _recipe(found)
            kind = "scene" if hasattr(found, "opened") else "asset"
            path = dest / (name + (".scene.gw.py" if kind == "scene" else ".gw.py"))
            files = {entry: raw, **inputs}
            result = Remix(kind=kind, revision=revision, source=review.source, asset=found.asset, name=name,
                           program=shown(path), copied=trust, authors=rows[-1]["authors"], licence=rows[-1]["licence"],
                           merge=found.sidecar.get("merge", "material"), params=recipe["params"],
                           inputs=sorted(files), imports=_imports(files))
        from greenware.ops.revisions import workspace_of

        if workspace_of(path) is None:
            result.history_note = (
                "Outside a workspace the ledger retains credit, but earlier source files are not kept. "
                "For export --history, run greenware init --path studio in an unused location. "
                "From that workspace, run remix with --collection pointing to the original collection, "
                "then build the copied program."
            )
        if trust:
            with _new(dest) as stage:
                _publish(stage, path, entry, raw.decode("utf8"), inputs, recipe, covered, rows, name, placed, prior)
        return result
