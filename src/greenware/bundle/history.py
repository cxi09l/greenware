"""A portable edit/remix chain. Its date and credit never enter the geometry fingerprint."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from pydantic import BaseModel

from greenware.bundle.storage import bad_bundle, relative_file
from greenware.errors import GreenwareError

_DIGEST = re.compile("[0-9a-f]{64}")
_NAME = re.compile("[A-Za-z][A-Za-z0-9_-]{0,63}")
# Only the edited top-level program inherits its explicitly selected base.
_PARENT = ContextVar("greenware_edit_parent", default=None)


@contextmanager
def editing(program: Path, source: str):
    token = _PARENT.set((program.resolve(), source))
    try:
        yield
    finally:
        _PARENT.reset(token)


def today():
    return datetime.now(timezone.utc).date().isoformat()


def root(side: dict, *, parent=None, when="", note="") -> dict:
    return {"asset": side["asset"], "source": side["source"], "fingerprint": side["fingerprint"],
            **({"merge": "group"} if side.get("merge") == "group" else {}),
            "version": side["source"][:12], "parent": parent, "date": when,
            "authors": side.get("authors", []), "licence": side.get("licence", "NOASSERTION"),
            "model": "", "note": note}


def _valid_text(value):
    return isinstance(value, str) and len(value) <= 256 and value.isprintable()


def _check(rows: list):
    if not isinstance(rows, list) or not rows:
        raise ValueError
    sources, parent = set(), None
    for row in rows:
        if not isinstance(row, dict) or set(row) - {"merge"} != {
            "asset", "source", "parent", "fingerprint", "version", "date", "authors", "licence", "model", "note"
        }:
            raise ValueError
        if (row.get("merge", "material") not in ("group", "material")
                or not _NAME.fullmatch(row["asset"]) or not _DIGEST.fullmatch(row["source"])
                or not _DIGEST.fullmatch(row["fingerprint"]) or row["parent"] != parent
                or row["source"] in sources or not isinstance(row["authors"], list) or len(row["authors"]) > 64
                or not all(_valid_text(t) for t in [*row["authors"], row["model"], row["note"],
                                                   row["version"], row["licence"], row["date"]])):
            raise ValueError
        if row["date"] and date.fromisoformat(row["date"]).isoformat() != row["date"]:
            raise ValueError
        parent = row["source"]
        sources.add(parent)


def encode(rows: list[dict]) -> bytes:
    """One row per line in a JSON document, with a checksum independent of whitespace."""
    _check(rows)
    entries = ",\n".join(json.dumps(row, sort_keys=True, ensure_ascii=False) for row in rows)
    digest = hashlib.sha256(entries.encode("utf8")).hexdigest()
    return ('{"greenware":"history-1","entries":[\n' + entries + '\n],"sha256":"' + digest + '"}\n').encode("utf8")


def decode(raw: bytes, *, source: str, side=None) -> list[dict]:
    try:
        doc = json.loads(raw)
        rows = doc["entries"]
        if (set(doc) != {"greenware", "entries", "sha256"} or doc["greenware"] != "history-1"
                or json.loads(encode(rows))["sha256"] != doc["sha256"]
                or rows[-1]["source"] != source or side is not None and
                any(rows[-1][k] != side[k] for k in ("asset", "fingerprint"))):
            raise ValueError
    except (TypeError, ValueError, KeyError, IndexError, RecursionError):
        raise bad_bundle("the history was cut, changed or belongs to a different revision") from None
    return rows


def _local(folder, asset, source=None, *, repair=False):
    """Check the original sidecar and history together. No geometry decode or program run."""
    from greenware.bundle.storage import file_inventory

    name = asset + ".gw.json"
    try:
        raw = relative_file(folder, name).read_bytes()
        side = json.loads(raw)
        if side.get("greenware") != "sidecar-1" or side.get("asset") != asset:
            return None
        if source is not None and side.get("source") != source:
            return None
        if repair:
            data = relative_file(folder, asset + ".history.json").read_bytes()
            return decode(data, source=side["source"], side=side)
        inventory, _ = file_inventory(folder, side["files"], asset)
        if inventory.get(name) == hashlib.sha256(raw).hexdigest():
            return read(folder, side, inventory)
    except (GreenwareError, OSError, ValueError, KeyError, AttributeError, TypeError):
        pass  # an ordinary rebuild can repair a damaged output from the workspace
    return None


def _require_no_remix(program: Path, side: dict):
    # A text editor can lose the footer, including the input declaration.
    # The record still identifies this fork if its folder has moved.
    from greenware.record.received import RECORD_BYTES, bounded

    for path in program.parent.glob("remix-*.json"):
        if not re.fullmatch("remix-[0-9a-f]{64}[.]json", path.name) or not path.is_file():
            continue
        try:
            record = json.loads(bounded(relative_file(program.parent, path.name), RECORD_BYTES))
        except (OSError, ValueError, RecursionError):
            continue
        if (isinstance(record, dict) and record.get("greenware") == "remix-1"
                and record.get("name") == side["asset"]):
            raise GreenwareError("BAD_REMIX", "This program lost its remix footer.",
                                 "Restore the last lines from the reviewed copy, then repeat the build.")


def attach_preview(bundle: dict, program: Path, text: str, output: Path | None):
    """Keep the selected branch on a miss. A plain sample needs no new author files."""
    from greenware.run.remix import origin

    side = bundle["sidecar"]
    parent = origin(text, bundle["files"])
    if not parent and _PARENT.get() is None:
        _require_no_remix(program, side)
        return
    ledger = for_program(program, side, output, origin=parent)
    if parent:
        attach(bundle, ledger)


def for_program(program: Path, side: dict, output: Path | None, *, origin=None) -> bytes:
    """Use a recorded edit base. A comparison row has no published edit base of its own."""
    from greenware.ops.revisions import revisions_dir

    chosen = _PARENT.get()
    parent = chosen[1] if chosen is not None and chosen[0] == program.resolve() else None
    folder = revisions_dir(program)
    previous = []
    scene = "scene" in side
    if not origin:
        _require_no_remix(program, side)
    if scene:
        from greenware.ops.scene_collection import previous_rows

        previous = previous_rows(program.parent, side["asset"], parent or side["source"])
    if folder is not None:
        key = parent or side["source"]
        if not _DIGEST.fullmatch(key):
            raise bad_bundle("the history has no valid source id")
        # Two branches can converge on identical source bytes. And one source can
        # have different fingerprints for different material slot layouts.
        from greenware.bundle.storage import bundle_session

        if not previous and output is not None:
            with bundle_session(output) as published:
                previous = (previous_rows(published, side["asset"], key) if scene
                            else _local(published, side["asset"], key) or [])
        kept = relative_file(folder, key + "/history.json")
        if not previous and kept.is_file():
            try:
                previous = decode(kept.read_bytes(), source=key)
            except OSError:
                raise bad_bundle("the workspace history is unreadable") from None
        elif not previous and parent:
            raise GreenwareError("NO_HISTORY", "The base predates workspace history.",
                                 "Build the original program once in this workspace before editing it.")
    if origin:
        if previous and previous[:len(origin["rows"])] != origin["rows"]:
            raise bad_bundle("the selected edit base and the remix disagree about their parents")
        if not previous:
            previous = origin["rows"]
            return encode([*previous, root(side, parent=previous[-1]["source"], when=today(), note="Remix")])
    elif previous and parents(previous):
        raise bad_bundle("an edit cannot remove the parent of a remix")
    # A revert selects the earlier node. A second build of a revision is not another parent.
    for i, row in enumerate(previous):
        if row["source"] == side["source"]:
            latest = {**row, "asset": side["asset"], "fingerprint": side["fingerprint"]}
            latest.pop("merge", None)
            if side.get("merge") == "group":
                latest["merge"] = "group"
            return encode([*previous[:i], latest])
    return encode([*previous, root(side, parent=parent, when="" if scene and not parent else today(),
                                   note="Edit" if parent else "Build")])


def attach(bundle: dict, raw: bytes):
    """The history is an inventoried author file. It cannot replace a local program input."""
    from greenware.bundle.write import _json_bytes

    side, files = bundle["sidecar"], bundle["files"]
    check_parents(side, decode(raw, source=side["source"], side=side))
    name = side["asset"] + ".history.json"
    if any(n.split("/")[0].casefold() == name.casefold() for n in files):
        raise GreenwareError("BUNDLE_FILE_CONFLICT", f"{name} is reserved for history.",
                             "Rename the program input and build again.")
    inventory = json.loads(files[side["files"]])
    inventory["history"] = inventory["files"][name] = hashlib.sha256(raw).hexdigest()
    files[name] = raw
    files[side["files"]] = _json_bytes(inventory)
    bundle["generation"] = hashlib.sha256(files[side["files"]]).hexdigest()


def history_files(folder: Path, header: dict, rows: list[dict], *, scene=False, retain=None, budget=None) -> set[str]:
    """An optional portable history has exactly one complete source per earlier row."""
    from greenware.run.recipe import source_of

    if "history_sources" not in header:
        return set()
    files = header["files"]
    bad = bad_bundle("the earlier programs and inputs do not match the history")
    if header["history_sources"] != [r["source"] for r in rows[:-1]]:
        raise bad
    kept = set()
    for row in rows[:-1]:
        source = row["source"]
        entry = row["asset"] + (".scene.gw.py" if scene else ".gw.py")
        prefix = f"history/{source}/"

        def member(name):
            key = prefix + name
            if key not in files or key in kept:
                raise bad
            path = relative_file(folder, key)
            raw = budget.read(path) if budget else path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != files[key]:
                raise bad
            kept.add(key)
            return raw

        meta = json.loads(member("revision.json"))
        fields = {"entry", "source", "inputs", "params", "merge", "fingerprint"}
        if scene:
            fields.add("assets")
        if (set(meta) != fields or meta["source"] != source
                or meta["merge"] != row.get("merge", "material") or meta["fingerprint"] != row["fingerprint"]
                or meta["entry"] != entry or not isinstance(meta["params"], dict)
                or not isinstance(meta["inputs"], list) or entry + ".lock" in meta["inputs"]):
            raise bad
        inputs = {name: member(name) for name in meta["inputs"]}
        program = member(entry)
        if scene:
            from greenware.bundle.ids import scene_source_id
            from greenware.ops.revisions import _input_digests

            if not isinstance(meta["assets"], list) or not all(_DIGEST.fullmatch(s) for s in meta["assets"]):
                raise bad
            actual = scene_source_id(program.decode("utf8"), meta["params"],
                                     _input_digests(inputs, entry), meta["assets"])
        else:
            actual = source_of(entry, program, meta["params"], inputs)
        if actual != source:
            raise bad
        if retain is not None:
            recipe = {"source": source, "params": meta["params"]}
            if scene:
                recipe["assets"] = [{"recipe": {"source": s}} for s in meta["assets"]]
            retain.append((entry, recipe, program.decode("utf8"), inputs))
    return kept


def parents(rows: list[dict]) -> list[dict]:
    """A remix references every asset transition, in order, including the original credit."""
    fields = ("asset", "version", "source", "fingerprint", "authors", "licence")
    return [{k: before[k] for k in fields} for before, after in zip(rows, rows[1:])
            if before["asset"] != after["asset"]]


def check_parents(side, rows):
    if side.get("remixed_from", []) != parents(rows):
        raise bad_bundle("the declared remix parents do not match the complete source history")


def protect_destination(folder: Path, metadata: str, side: dict):
    """A second writer may have published after the name check. Called inside the output lock."""
    incoming = side.get("remixed_from") or []
    if not folder.is_dir():
        return
    try:
        saved = json.loads(relative_file(folder, metadata).read_bytes())
        previous = saved.get("remixed_from") or []
    except (AttributeError, OSError, ValueError, RecursionError, GreenwareError):
        if not incoming or not any(folder.iterdir()):
            return  # ordinary builds can still repair damaged inventory
        previous = []
    if previous == incoming:
        return
    if previous and not incoming:
        raise GreenwareError("BAD_REMIX", "The existing build has a remix parent that this program omits.",
                             "Restore the original remix footer and input, or use another output folder.")
    raise GreenwareError("DESTINATION_EXISTS", f"{folder.name!r} is already used by a different build.",
                         "Choose another output folder for this remix to keep the existing build.")


def read(folder, side, inventory, *, budget=None):
    def read_file(key):
        path = relative_file(folder, key)
        return budget.read(path) if budget else path.read_bytes()

    name = side["asset"] + ".history.json"
    header = json.loads(read_file(side["files"]))
    if "history" not in header:
        if "history_sources" in header:
            raise bad_bundle("the earlier programs have no history")
        recipe_name = side.get("recipe")
        if name in inventory and recipe_name == side["asset"] + ".recipe.json" and recipe_name in inventory:
            # Old builds allowed local inputs with this spelling.
            raw = read_file(recipe_name)
            if hashlib.sha256(raw).hexdigest() != inventory[recipe_name]:
                raise bad_bundle("the recipe differs from its inventory")
            recipe = json.loads(raw)
            if name not in recipe["files"]:
                raise bad_bundle("the file inventory has lost its history entry")
        rows = [root(side)]
    else:
        try:
            raw = read_file(name)
        except OSError:
            raise bad_bundle("the history named in the inventory is missing") from None
        if inventory.get(name) != header["history"] or hashlib.sha256(raw).hexdigest() != header["history"]:
            raise bad_bundle("the history differs from the reviewed file inventory")
        rows = decode(raw, source=side["source"], side=side)
    check_parents(side, rows)
    earlier = history_files(folder, header, rows, budget=budget)
    # Distinguish a legitimate author input named history/x from a lost
    # delivery header, and never strip an input needed by today's program.
    if earlier or any(n.startswith("history/") for n in inventory):
        recipe = side.get("recipe")
        current = (set(json.loads(read_file(recipe))["files"]) if recipe else set())
        if earlier != {n for n in inventory if n.startswith("history/") and n not in current}:
            raise bad_bundle("the portable history and the program's own inputs overlap or are incomplete")
    return rows


class HistoryResult(BaseModel):
    asset: str
    history: list[dict]
    earlier: int

    def text(self):
        lines = [f"{self.asset}  {len(self.history)} revisions  {self.earlier} earlier"]
        for row in self.history:
            lines.append(f"{row['date']}  {row['asset']}  {row['source']}  {row['note']}")
        return "\n".join(lines)


def report(program: str) -> HistoryResult:
    from greenware.ops.library import _publication
    from greenware.record.limits import LIMITS

    path = Path(program).expanduser()
    directory = path.parent if path.is_file() else path
    with _publication(directory, recover=False) as found:
        suffix = ".scene.gw.py" if hasattr(found, "opened") else ".gw.py"
        if directory != path and path.name != found.asset + suffix:
            raise GreenwareError("BAD_ARGUMENT", f"{path.name} is not the program this bundle contains.",
                                 "Give the bundle folder as program with history=True.")
        rows = found.history or [root(found.sidecar)]
        keep, used = [], 0
        for row in reversed(rows):
            used += len(json.dumps(row)) + 1
            if used > LIMITS["source_chars"] - 256:
                break
            keep.append(row)
        return HistoryResult(asset=found.asset, history=keep[::-1], earlier=len(rows) - len(keep))
