"""Resume a reviewed model under its existing name. Inspection and copying never run the program."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

from pydantic import BaseModel

from greenware.bundle import history
from greenware.bundle.ids import normalise_text
from greenware.bundle.storage import bad_bundle, bundle_session, relative_file
from greenware.errors import GreenwareError
from greenware.ops import revisions
from greenware.ops.export import _credit
from greenware.ops.library import DEFAULT, _apart, _available, _commit, _path, _stage, _stored, _writing
from greenware.ops.paths import shown
from greenware.ops.remix import _earlier, _imports, _recipe, _unused
from greenware.ops.table import operation


class Checkout(BaseModel):
    kind: str
    revision: str
    bundle_generation: str
    source: str
    asset: str
    copied: bool
    program: str
    merge: str
    params: dict
    authors: list[str]
    licence: str
    inputs: list[str]
    imports: list[str]
    history_sources: list[str]
    missing_sources: list[str]

    def text(self):
        lines = [f"{self.asset}  {self.program}  {'copied' if self.copied else 'preview only'}",
                 f"edit base  {self.source}",
                 f"merge  {self.merge}    params  {json.dumps(self.params, ensure_ascii=False)}",
                 f"credit  {', '.join(self.authors) or 'unspecified'}  {self.licence}",
                 f"inputs  {', '.join(self.inputs)}", f"static imports  {', '.join(self.imports) or 'none found'}",
                 f"earlier sources supplied  {len(self.history_sources)}"]
        if self.missing_sources:
            lines.append(f"{len(self.missing_sources)} earlier sources absent from this copy. "
                         "For a complete handoff, ask for an author export with --history.")
        lines.append("No code ran. " + ("Use the edit base, params and merge above for your first edit."
                     if self.copied else "Inspect the actual program and inputs, including dynamic imports. "
                     "After review, repeat checkout with --trust to make a working copy."))
        return "\n".join(lines)


@dataclass
class _Revision:
    entry: str
    recipe: dict
    text: str
    inputs: dict[str, bytes]
    ledger: bytes


def _conflict(source):
    return GreenwareError("REVISION_CONFLICT", f"Revision {source} has a different history or entry here.",
                          "Use a fresh workspace for this handoff. Keep the existing program and credit.")


def _revisions(found, rows, current):
    """Retain each supplied ancestor plus the current layout and every placed version."""
    items = {}
    earlier = {}
    supplied = set()

    def add(entry, recipe, text, inputs, chain):
        source = recipe["source"]
        rev = _Revision(entry, recipe, normalise_text(text), inputs, history.encode(chain))
        if source in items and (rev.entry, rev.ledger) != (items[source].entry, items[source].ledger):
            raise _conflict(source)
        items[source] = rev

    for chain, sources in _earlier(found, rows):
        for end, (entry, recipe, text, files) in enumerate(sources, 1):
            add(entry, recipe, text, files, chain[:end])
            supplied.add(recipe["source"])

    def tip(parts, chain):
        entry, raw, _, recipe, covered, _ = parts
        for row in chain[:-1]:
            earlier[row["source"]] = None
        add(entry, recipe, raw.decode("utf8"), covered, chain)

    if hasattr(found, "opened"):
        for child in found.opened.assets:
            root = history.root(child.sidecar)
            chain = child.history or [root]
            source = root["source"]
            if source in supplied and chain == [root]:
                # A placed, uncredited root can omit its own ledger. If another
                # variant includes it as an ancestor, keep the recorded build
                # date and note. Never fill in a different parent or credit.
                prior = history.decode(items[source].ledger, source=source)
                if len(prior) == 1 and {**prior[0], "date": "", "note": ""} == root:
                    chain = prior
            tip(_recipe(child), chain)
    tip(current, rows)
    return items, [s for s in earlier if s in supplied], [s for s in earlier if s not in items]


def _compatible(program, folder, items):
    """The revision store reuses an existing source. Do not silently substitute a different branch."""
    for key, item in items.items():
        meta = relative_file(folder, key + "/revision.json")
        kept = relative_file(folder, key + "/history.json")
        if meta.is_file():
            rev = revisions.load(program, key)
            if rev.entry != item.entry or (kept.exists() and kept.read_bytes() != item.ledger):
                raise _conflict(key)
        elif meta.parent.exists():
            raise _conflict(key)


@operation("checkout", collection=True, mcp=False)
def checkout(revision: str, *, collection: str = DEFAULT, out: str = "programs", trust: bool = False) -> Checkout:
    """Inspect a saved asset or scene, then continue editing it under its original name.

    Args:
        revision: full immutable id from save or fetch. Use remix for a different name.
        collection: private folder containing the reviewed revision.
        out: parent folder for the new working copy in an initialized workspace.
        trust: after reviewing all inputs, copy the exact program and record the delivered edit bases.
            No code runs here. A later build or edit can execute the copy as local code.
    """
    with _writing():
        root = _path(collection)
        with _stored(root, revision, recover=False) as (review, found):
            name = found.asset
            dest = _path(_path(out) / name)
            _apart(dest, root)
            _unused(dest, name)
            rows = _credit(found, review)
            current = _recipe(found)
            entry, raw, inputs, recipe, _, _ = current
            files = {entry: raw, **inputs}
            path = dest / entry
            items, supplied, missing = _revisions(found, rows, current)
            result = Checkout(kind="scene" if hasattr(found, "opened") else "asset", revision=revision,
                              bundle_generation=found.generation, source=review.source, asset=name,
                              program=shown(path), copied=trust, params=recipe["params"],
                              merge=found.sidecar.get("merge", "material"), inputs=sorted(files),
                              imports=_imports(files), authors=rows[-1]["authors"], licence=rows[-1]["licence"],
                              history_sources=supplied, missing_sources=missing)
        if not trust:
            return result
        workspace = revisions.workspace_of(path)
        if workspace is None:
            raise GreenwareError("NO_WORKSPACE", "The working copy needs a workspace to keep its edit base.",
                                 "Use greenware init in a new folder, then run checkout from that workspace.")
        _apart(dest, workspace / ".greenware")
        store = _path(workspace / ".greenware" / "revisions")
        _apart(store, root)
        _available(dest)
        with _stage(dest) as stage:
            for filename, data in files.items():
                target = relative_file(stage, filename)
                if any(s.casefold() == ".greenware" for s in target.relative_to(stage).parts):
                    raise bad_bundle("an input overlaps workspace records")
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as f:
                    f.write(data)
            # A blocked or interrupted destination must not select new edit
            # bases. Keep the destination lock until publication is complete.
            with bundle_session(dest, recover=False):
                _available(dest)
                _compatible(path, store, items)
                for item in items.values():
                    revisions.store(path.with_name(item.entry), item.text, item.recipe, item.inputs,
                                    history=item.ledger)
                _compatible(path, store, items)
                _commit(stage, dest)
        return result
