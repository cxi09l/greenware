"""Copy a reviewed revision without modifying its original files or granting trust."""
from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path

from pydantic import BaseModel, Field

from greenware.bundle import history as ledger
from greenware.bundle.storage import bad_bundle, relative_file
from greenware.errors import GreenwareError
from greenware.ops.library import DEFAULT, _apart, _copy_members, _digest, _new, _path, _publication, _stored, _writing
from greenware.ops.paths import shown
from greenware.ops.table import operation


class Exported(BaseModel):
    asset: str
    source: str
    output_id: str
    fingerprint: str
    bundle_generation: str
    bundle: str
    runtime: bool
    history_sources: list[str]
    glb_bytes: dict[str, int] | None = Field(default=None, exclude_if=lambda value: value is None)

    def text(self):
        kind = "runtime" if self.runtime else "author"
        text = f"{self.asset}  {kind} copy  {self.bundle}/\nsource  {self.source}\ngeneration  {self.bundle_generation}"
        if self.glb_bytes:
            s = self.glb_bytes
            text += (f"\nGLB bytes  {s['ordinary']:,} ordinary, {s['compressed']:,} with meshopt"
                     f" ({s['images']:,} embedded images). Load with MeshoptDecoder.")
            if s["ordinary"] <= s["compressed"]:
                text += "\nCompression did not save space. Omit compress for an ordinary game copy."
        return text


@contextmanager
def _original(bundle, revision, collection):
    if revision is not None:
        with _stored(collection, revision) as pair:
            yield pair
    else:
        with _publication(bundle) as found:
            yield None, found


def _credit(found, review):
    rows = list(found.history or [ledger.root(found.sidecar)])
    if review is not None:
        latest = rows[-1]
        original = latest["licence"]
        if original != "NOASSERTION" and review.licence not in (original, "NOASSERTION"):
            raise GreenwareError("BAD_ARGUMENT", "The review conflicts with the recorded licence.",
                                 "Use the existing credit or review the source with its original licence.")
        rows[-1] = {**latest, "authors": list(dict.fromkeys([*latest["authors"], *review.authors])),
                    "licence": review.licence if original == "NOASSERTION" else original,
                    "model": review.model or latest["model"], "note": review.note or latest["note"]}
    ledger.check_parents(found.sidecar, rows)
    return rows


def _earlier(found, stage, rows, index):
    """An earlier program needs its exact parameters and local inputs for a rebuild."""
    from greenware.bundle.write import _json_bytes
    from greenware.ops.revisions import load

    def add(name, data):
        path = relative_file(stage, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            raise bad_bundle(f"{name} collides with an input in the bundle")
        with path.open("xb") as output:
            output.write(data)
        index["files"][name] = _digest(data)

    suffix = ".scene.gw.py" if hasattr(found, "opened") else ".gw.py"
    sources = []
    for row in rows[:-1]:
        source = row["source"]
        prefix = f"history/{source}/"
        if source in index.get("history_sources", []):
            sources.append(source)
            continue
        try:
            previous = load(found.path / (found.asset + suffix), source)
        except GreenwareError as exc:
            if exc.code not in ("NO_WORKSPACE", "NO_REVISION"):
                raise
            fix = "Export the original bundle in its workspace, or omit --history to keep just the ledger."
            if exc.code == "NO_WORKSPACE":
                fix += (" For future edits or a fresh remix, run greenware init --path studio with a new folder. "
                        "Keep the program and its builds there. For a remix, supply the original --collection path.")
            raise GreenwareError("HISTORY_UNAVAILABLE", f"The earlier program {source} is absent here.", fix) from None
        if previous.entry != row["asset"] + suffix or (previous.assets is not None) != hasattr(found, "opened"):
            raise bad_bundle("the previous program name differs from its history")
        add(prefix + previous.entry, previous.text.encode("utf8"))
        # The package resolver's lock is deliberately outside a source id.
        inputs = {n: d for n, d in previous.inputs.items() if n != previous.entry + ".lock"}
        for name, data in inputs.items():
            add(prefix + name, data)
        add(prefix + "revision.json", _json_bytes({"entry": previous.entry, "source": source,
                                                   "merge": row.get("merge", "material"),
                                                   "fingerprint": row["fingerprint"],
                                                   "params": previous.params, "inputs": sorted(inputs),
                                                   **({"assets": previous.assets} if previous.assets is not None else {})}))
        sources.append(source)
    index["history_sources"] = sources
    return sources


def _full(found, stage: Path, rows: list[dict], *, history: bool, credit: bool):
    from greenware.bundle.write import _json_bytes

    if hasattr(found, "opened"):
        from greenware.ops.scene_collection import full

        return full(found, stage, rows, history=history, credit=credit)
    raw = relative_file(found.path, found.sidecar["files"]).read_bytes()
    if _digest(raw) != found.generation:
        raise bad_bundle("the file inventory changed while preparing the author copy")
    index = json.loads(raw)
    omit = set()
    stripping = not history and "history_sources" in index
    if stripping:
        omit = ledger.history_files(found.path, index, rows)
        del index["history_sources"]
        for name in omit:
            del index["files"][name]
    _copy_members(found, stage, omit=omit)
    if not history and not credit and not stripping:
        return []
    path = relative_file(stage, found.sidecar["files"])
    if credit:
        name = found.asset + ".history.json"
        if name in index["files"] and "history" not in index:
            raise bad_bundle(f"{name} already holds an input")
        data = ledger.encode(rows)
        relative_file(stage, name).write_bytes(data)
        index["history"] = index["files"][name] = _digest(data)
    kept = _earlier(found, stage, rows, index) if history and len(rows) > 1 else []
    path.write_bytes(_json_bytes(index))
    return kept


@operation("export", collection=True)
def export(out: str, *, bundle: str | None = None, revision: str | None = None, collection: str = DEFAULT,
           runtime: bool = False, history: bool = False, compress: str | None = None) -> Exported:
    """Copy a bundle or saved revision into a new folder. Never overwrite an existing folder.

    Args:
        out: the exact fresh destination folder.
        bundle: the original full bundle. Supply this or revision.
        revision: a save result's revision, to include the credit on that review.
        collection: the folder used for save when selecting a revision.
        runtime: game files only, with lineage, credit and inventory. No program or parts record.
        history: include earlier program texts, parameters and local inputs from this workspace.
        compress: "meshopt" for an opt-in web runtime copy. Its loader needs MeshoptDecoder.
    """
    return _export(out, bundle=bundle, revision=revision, collection=collection, runtime=runtime,
                   history=history, compress=compress)


def _export(out, *, bundle=None, revision=None, collection=DEFAULT, runtime=False, history=False, compress=None,
            identify=None):
    """Let a stamped delivery identify the original under the same read lock as the copy."""
    if (bundle is None) == (revision is None):
        raise GreenwareError("BAD_ARGUMENT", "Choose one source for the copy.",
                             "Give either bundle or revision with a new out folder.")
    if runtime and history:
        raise GreenwareError("BAD_ARGUMENT", "A game copy cannot carry earlier programs.",
                             "Leave history off for a game, or omit runtime to send an author copy.")
    if compress is not None and (compress != "meshopt" or not runtime):
        raise GreenwareError("BAD_ARGUMENT", "Only the web game copy supports compression.",
                             'Set runtime=True and compress="meshopt", or leave compress out.')
    sizes = {"ordinary": 0, "compressed": 0, "images": 0} if compress else None
    with _writing():
        dest = _path(out)
        origin = _path(collection) if revision is not None else _path(bundle)
        _apart(dest, origin)
        with _new(dest) as stage:
            with _original(bundle, revision, origin) as (review, found):
                rows = _credit(found, review)
                if identify is not None:
                    identify(found)
                if runtime:
                    if hasattr(found, "opened"):
                        from greenware.ops.scene_collection import game_copy as write
                    else:
                        from greenware.bundle.runtime import write

                    write(found, stage, rows, compress=compress, sizes=sizes)
                    sources = []
                else:
                    sources = _full(found, stage, rows, history=history, credit=review is not None)
            with _publication(stage, runtime=runtime) as result:
                side = result.sidecar
                if any(side[k] != found.sidecar[k] for k in ("asset", "source", "fingerprint", "output_id")):
                    raise bad_bundle("the copy does not identify the reviewed revision")
                answer = Exported(asset=result.asset, source=side["source"], output_id=side["output_id"],
                                  fingerprint=side["fingerprint"], bundle_generation=result.generation,
                                  bundle=shown(dest), runtime=runtime, history_sources=sources, glb_bytes=sizes)
        return answer
