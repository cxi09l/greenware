"""Search for editable Greenware programs and copy their complete workshops."""
from __future__ import annotations

from hashlib import sha256
from importlib.resources import files
from io import BytesIO
import json
from pathlib import Path
import re
from typing import Any
from zipfile import BadZipFile, ZipFile

from greenware.errors import GreenwareError

__all__ = ["search", "copy", "read"]


def _bundle():
    # Keeping the authored programs inside a data archive makes them non-importable.
    return ZipFile(BytesIO(files(__name__).joinpath("workshops.zip").read_bytes()))


def _broken():
    return GreenwareError("BAD_ARGUMENT", "The installed example library is missing or damaged.",
                          "Reinstall Greenware or refresh the checkout with scripts/pack_examples.py.")


def _entries(archive: ZipFile) -> list[dict[str, Any]]:
    index = json.loads(archive.read("index.json"))
    if index["schema"] != 1:
        raise _broken()
    result = []
    for entry in index["examples"]:
        name = entry["entry"].split("/")[0]
        workshop = index["workshops"][name]
        purpose = next((t for t in entry["tags"] if t in {"showcase", "technique", "component"}), "technique")
        result.append({"requires": [], **entry, "kind": "example", "purpose": purpose, "sha256": workshop["sha256"],
                       "files": list(workshop["files"])})
    return result


def _words(text: str) -> set[str]:
    from greenware.guide.words import stem

    return {stem(word) for word in re.findall(r"[a-z0-9]+", text.casefold())}


def search(query: str = "", *, tag: str | None = None) -> list[dict[str, Any]]:
    """Return JSON-ready entries. Match every query word and, optionally, an exact tag.

    A blank query lists showcase work first, then techniques and reusable components. The files and SHA-256 cover the complete
    workshop, including the Python helpers needed to revise or build its scenes.
    No example code is loaded.
    """
    if not isinstance(query, str) or (tag is not None and not isinstance(tag, str)):
        raise TypeError("query and tag must be text")
    try:
        with _bundle() as bundle:
            entries = _entries(bundle)
    except (BadZipFile, KeyError, OSError, TypeError, ValueError):
        raise _broken() from None
    terms = _words(query)
    if query.strip() and not terms:
        return []
    ranked = []
    for row in entries:
        if tag and tag.strip().casefold() not in row["tags"]:
            continue
        name = _words(row["title"] + " " + row["entry"] + " " + row["id"])
        tags = _words(" ".join(row["tags"]))
        if terms - name - tags - _words(row["description"] + " " + row["edit"]):
            continue
        exact = query.strip().casefold() in (row["id"], row["entry"], row["title"].casefold())
        score = 100 * exact + 4 * len(terms & name) + 2 * len(terms & tags)
        ranked.append((score, row))
    # Exact titles and relevant matches win. Purpose breaks ties, including the unfiltered list.
    order = {"showcase": 0, "technique": 1, "component": 2}
    ranked.sort(key=lambda item: (-item[0], order[item[1]["purpose"]]))
    return [row for _, row in ranked]


def _sources(archive, row):
    """Check every member before opening the output folder. Never extract an archive path."""
    folder, _, entry = row["entry"].partition("/")
    if not re.fullmatch(r"[a-z][a-z0-9_]*", folder):
        raise _broken()
    result = {}
    digest = sha256()
    for relative in row["files"]:
        group, _, name = relative.partition("/")
        if (group != folder or name in result
                or not re.fullmatch(r"README\.md|[a-z][a-z0-9_]*(?:\.scene\.gw|\.gw)?\.py", name)):
            raise _broken()
        data = archive.read(relative)
        digest.update(relative.encode() + b"\0" + data + b"\0")
        result[name] = data
    if entry not in result or digest.hexdigest() != row["sha256"]:
        raise _broken()
    return folder, entry, result


def _find(archive, id: str):
    """The entry an ID names, or the one a listed file belongs to, and that file's path."""
    rows = _entries(archive)
    match = next((row for row in rows if row["id"] == id), None)
    if match is not None:
        return match, match["entry"]
    path = id.removeprefix("example:")
    # A shared helper belongs to the whole workshop, so any of its entries leads to it.
    holders = [row for row in rows if path in row["files"]]
    match = next((row for row in holders if row["entry"] == path), holders[0] if holders else None)
    return match, path


def read(id: str) -> tuple[str, str, dict[str, Any]]:
    """Return one file's path, its text and the entry it belongs to. Nothing is written or run.

    Give an example ID for its main program, such as 'example:gallery/lion', or 'example:' and a path
    from its files for a helper, such as 'example:gallery/statuary.py'.
    """
    try:
        with _bundle() as bundle:
            row, path = _find(bundle, id)
            if row is None:
                raise GreenwareError("BAD_ARGUMENT", f"Unknown example or file {id[:80]!r}.",
                                     "Find an ID with discover(kind='example', query='lion'). "
                                     "discover(ids=['example:gallery/lion']) lists the files beside it.")
            _, _, sources = _sources(bundle, row)
            text = sources[path.partition("/")[2]].decode("utf-8")
    except (BadZipFile, KeyError, OSError, TypeError, ValueError):
        raise _broken() from None
    return path, text, row


def copy(id: str, *, out: str | Path) -> Path:
    """Create out/<workshop> exclusively and return the absolute program path.

    This copies local Python sources and their guide. Inspect the sources before
    running them. To make a second revision, choose a different parent folder.
    """
    if not isinstance(id, str) or not isinstance(out, (str, Path)) or not str(out).strip():
        raise GreenwareError("BAD_ARGUMENT", "Provide an example ID and a destination folder.",
                              "Try examples.copy('example:trailstop/bench', out='programs').")
    try:
        with _bundle() as bundle:
            match = next((row for row in _entries(bundle) if row["id"] == id), None)
            if match is None:
                raise GreenwareError("BAD_ARGUMENT", f"Unknown example ID {id[:80]!r}.",
                                      "Use greenware examples to list the available IDs.")
            folder, entry, sources = _sources(bundle, match)
    except (BadZipFile, KeyError, OSError, TypeError, ValueError):
        raise _broken() from None

    try:
        root = Path(out).expanduser()
        root.mkdir(exist_ok=True, parents=True)
        directory = root.resolve() / folder
        directory.mkdir()
    except FileExistsError:
        raise GreenwareError("BAD_ARGUMENT", f"The destination already has a file or folder for {folder!r}.",
                              "Choose another output folder. Existing files are kept.") from None
    except (OSError, ValueError, RuntimeError):
        raise GreenwareError("BAD_ARGUMENT", "Cannot create the workshop in this output folder.",
                              "Choose a writable parent for the new workshop.") from None
    try:
        for name, data in sources.items():
            with (directory / name).open("xb") as file:
                file.write(data)
    except OSError:
        raise GreenwareError("BAD_ARGUMENT", f"Could not finish writing the {folder!r} workshop.",
                              "Inspect the partial copy and retry in a new writable folder.") from None
    return directory / entry
