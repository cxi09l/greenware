"""`source` and `edit`: read a whole program, or the part of a longer one a search finds, and make exact
replacements in it from a named source id, then build (spec: The agent toolchain, Revisions)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Literal

from pydantic import BaseModel, Field

from greenware.bundle.history import HistoryResult
from greenware.ops.build import BuildResult
from greenware.ops.scene import SceneResult
from greenware.ops.table import operation

AROUND_MAX = 50


class Excerpt(BaseModel):
    start: int = Field(description="first line shown, counted from 1")
    end: int = Field(description="last line shown")
    text: str = Field(description="the lines from start to end, joined by newlines")


class SourceResult(BaseModel):
    program: str
    lines: int = Field(description="the program's length in lines")
    source: str | None = Field(description="kept source id for this bundle or newest matching working copy, if available")
    example: str | None = Field(default=None, exclude_if=lambda v: v is None,
                                description="for a packaged example: the command that copies its workshop, to edit or build")
    found: list[int] = Field(description="the line each match starts on (at most 50)")
    matches: int = Field(description="how many times the search matched")
    excerpts: list[Excerpt]
    truncated: bool = Field(description="True when more lines matched than are shown, or, read whole, when the "
                                        "program is longer than one answer shows")
    params: list[dict] | None = Field(
        default=None, exclude_if=lambda v: v is None,
        description="with params: each parameter once, with its kind, what it allows, its default and, from a built "
                    "bundle, the value built with; read without running the program")
    edit_note: str | None = Field(default=None, exclude_if=lambda v: v is None,
                                  description="when another parameter study differs from the default bundle")
    params_read: str | None = Field(default=None, exclude_if=lambda v: v is None,
                                    description="with params: where they were read, a built bundle or the text")
    families: dict | None = Field(default=None, exclude_if=lambda v: v is None,
                                  description="with params, from a built bundle: the families it took, each with its "
                                              "module, digest, values and any value it replaced")
    merge: str | None = Field(default=None, exclude_if=lambda v: v is None,
                              description="with params, the inspected asset bundle's merge mode")

    def text(self) -> str:
        built = self.params_read is not None and not self.params_read.startswith("as written")
        sid = (f"source {self.source[:8]}.." if self.source else
               "packaged example, read only" if self.example else
               "built, with no revision kept to edit from" if built else "not built as it stands")
        head = f"{self.program}   {self.lines} lines   {sid}"
        if self.found or self.matches:
            head += f"   {self.matches} match{'es' if self.matches != 1 else ''}"
        out = [head]
        if self.edit_note:
            out.append(self.edit_note)
        if self.example:
            out.append(f"To edit or build it: {self.example}")
        found = set(self.found)
        for ex in self.excerpts:
            width = len(str(ex.end))
            out.append("")
            out += [f"{'>' if n in found else ' '}{n:>{width}}  {line}"
                    for n, line in enumerate(ex.text.split("\n"), ex.start)]
        if self.truncated and not self.found and not self.matches and self.excerpts and self.excerpts[0].start == 1:
            out += ["", f"(the program is longer than one answer shows: read on from line {self.excerpts[-1].end + 1} "
                        "with line and around, or search with find)"]
        elif self.truncated:
            out += ["", "(more lines matched than are shown: narrow the search, or read from a line)"]
        if self.params is not None:
            from greenware.ops.written import row_text

            out += ["", f"PARAMS, {self.params_read}" if self.params else f"PARAMS: none read, {self.params_read}"]
            out += [row_text(r) for r in self.params]
            if self.merge:
                out.append(f"merge {self.merge}")
            for name, fam in (self.families or {}).items():
                if not isinstance(fam, dict):  # what was left out, counted
                    out.append(str(fam))
                    continue
                out.append(f"family {name!r} from {fam.get('module')} ({str(fam.get('digest'))[:8]}..)"
                           + (f", replaced here: {', '.join(fam['replaced'])}" if fam.get("replaced") else ""))
        return "\n".join(out)


def _read(program: str):
    from greenware.bundle.ids import normalise_text
    from greenware.errors import GreenwareError
    from greenware.ops.build import _program_path

    path = _program_path(program, None)
    raw = path.read_bytes()
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise GreenwareError("BAD_PROGRAM", f"{path.name} is not UTF-8 text", "save the program as UTF-8") from None
    return path, raw, normalise_text(decoded)


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


@operation("source")
def source(program: str, find: str | None = None, line: int | None = None, around: int = 5,
           regex: bool = False, params: bool = False, history: bool = False) -> SourceResult | HistoryResult:
    """Read a program: the whole of it with no find and no line, up to 64,000 characters; or the lines around
    each match of `find`, or around `line`, for a longer program or a narrow read.

    Args:
        program: path of the program, name.gw.py, or its author bundle folder for the exact built copy. Or a
            packaged example's ID, such as example:gallery/lion, or example: and a path from its files for a
            helper, such as example:gallery/statuary.py.
        find: text to search for, exactly as written (it may span lines); with regex, a Python regular expression.
        line: a line to read around, counted from 1, when not searching.
        around: lines shown before and after each match or line (0 to 50).
        regex: treat find as a regular expression.
        params: list the program's PARAMS, each with what it allows, read without running it; without find or
            line, nothing else.
        history: show the verified revision chain. Give a bundle folder or its main program.
    """
    from greenware.errors import GreenwareError
    from greenware.ops import revisions
    from greenware.ops.paths import shown
    from greenware.record.limits import LIMITS

    packaged = isinstance(program, str) and program.startswith("example:")
    if history:
        if packaged:
            raise GreenwareError("BAD_ARGUMENT", "A packaged example has no revision history.",
                                 "Read it without history. A copy you build keeps its own.")
        from greenware.bundle.history import report

        if params or find is not None or line is not None or regex or around != 5:
            raise GreenwareError("BAD_ARGUMENT", "History reads the ledger separately from the program.",
                                 "Give just the bundle folder as program and history=True.")
        return report(program)
    if not 0 <= around <= AROUND_MAX:
        raise GreenwareError("BAD_ARGUMENT", f"around must be from 0 to {AROUND_MAX}", "for example --around 5")
    if find is not None and line is not None:
        raise GreenwareError("BAD_ARGUMENT", "give find or line, not both", "search with find, or read at a line")
    if find == "":
        raise GreenwareError("BAD_ARGUMENT", "find is empty", "give the text to search for")
    from greenware.ops.written import bounded, built_params, bundle_program, kept_params, params_as_written

    built = example = None
    try:
        given = Path(program).expanduser()
        if packaged:
            from greenware import examples

            name, text, entry = examples.read(program)
            path, example = Path(name), f"greenware examples --copy {entry['id']} --out programs"
            if params and not name.endswith(".gw.py"):
                raise GreenwareError("BAD_ARGUMENT", f"{name} is a helper, and only a program has PARAMS.",
                                     f"Read the program's with source(program={entry['id']!r}, params=True).")
        elif given.is_dir():
            path, text, built = bundle_program(given)
        else:
            path, _, text = _read(program)
    except GreenwareError as exc:
        if exc.code != "NOT_A_PROGRAM" or not program.lower().endswith(".md"):
            raise
        raise GreenwareError(
            exc.code, exc.message,
            "source reads .gw.py programs. For live skill guidance call "
            "discover(ids=['guide:program-contract', 'guide:review-and-measures']) or run "
            "greenware discover --ids guide:program-contract guide:review-and-measures",
        ) from None
    rows = text.split("\n")
    if rows and rows[-1] == "":
        rows.pop()  # the newline that ends the last line starts no line of its own
    total = len(rows)
    starts: list[tuple[int, int]] = []  # (first line, last line) of each match
    if find is not None:
        if regex:
            try:
                pattern = re.compile(find, re.MULTILINE)
            except re.error as e:
                raise GreenwareError("BAD_ARGUMENT", f"find is not a regular expression: {e}",
                                     "fix the expression, or search without regex") from None
            spans = [(m.start(), max(m.start(), m.end() - 1)) for m in pattern.finditer(text) if m.end() > m.start()]
        else:
            spans, at = [], text.find(find)
            while at >= 0:
                spans.append((at, at + len(find) - 1))
                at = text.find(find, at + len(find))
        starts = [(_line_of(text, a), _line_of(text, b)) for a, b in spans]
    elif line is not None:
        if not 1 <= line <= max(total, 1):
            raise GreenwareError("BAD_ARGUMENT", f"line {line} is not in the program, which has {total} lines",
                                 f"give a line from 1 to {total}")
        starts = [(line, line)]
    whole = find is None and line is None and not params  # the whole program, bounded by characters alone
    if whole:
        starts = [(1, total)] if total else []
        around = 0
    elif params and find is None and line is None:
        starts = []
    limit = total if whole else LIMITS["source_lines"]
    windows: list[list[int]] = []
    for a, b in starts:
        lo, hi = max(1, a - around), min(total, b + around)
        if windows and lo <= windows[-1][1] + 1:
            windows[-1][1] = max(windows[-1][1], hi)
        else:
            windows.append([lo, hi])
    # Bounded twice: by lines, and by characters, so one very long line cannot fill an agent's context.
    chars_left, lines_left, truncated, excerpts = LIMITS["source_chars"], limit, False, []
    for lo, hi in windows:
        taken: list[str] = []
        for n in range(lo, hi + 1):
            row = rows[n - 1]
            # Each line is charged with its newline, as the file holds it: a last line with none is charged none.
            newline = 1 if n < total or text.endswith("\n") else 0
            if lines_left == 0 or chars_left <= 0:
                truncated = True
                break
            if len(row) + newline > chars_left:
                truncated = True
                if whole and (taken or excerpts):
                    break  # a whole read stops at a line's end, so the next read starts at the next line
                row = row[:chars_left]
            taken.append(row)
            lines_left, chars_left = lines_left - 1, chars_left - len(row) - newline
        if taken:
            excerpts.append(Excerpt(start=lo, end=lo + len(taken) - 1, text="\n".join(taken)))
        if truncated:
            break
    if example:
        listed = bounded(params_as_written(text, None) or [], None)[0] if params else None
        return SourceResult(program=f"example:{path.as_posix()}", lines=total, source=None, example=example,
                            found=[a for a, _ in starts][:50] if find is not None else [],
                            matches=len(starts) if find is not None else 0, excerpts=excerpts, truncated=truncated,
                            params=listed,
                            params_read="as written in the example" if params else None)
    stem = path.name.removesuffix(".gw.py")
    inside = built is not None or any(
        path.with_name(stem + suffix).exists() for suffix in (".files.json", ".gw.json", ".parts.json"))
    if built is None:
        built = built_params(path, text, inside=inside)
    # Don't label a damaged bundle with some other build of the same Python.
    kept = (revisions.settings_for(path, text, source=built.source if inside else None)
            if not inside or built else None)
    source_id = kept[0] if kept else None
    param_rows = read = families = merge = None
    if params:
        if built and (not kept or built.source == source_id):
            param_rows, families, merge = built.rows, built.families, built.merge
            where = "its sidecar" if merge else "its scene record"
            read = f"as {shown(built.folder)} was built with them ({where})"
        elif kept:
            param_rows = kept_params(path, text, kept[1])
            read = f"as built in revision {source_id[:12]}"
            if not path.name.endswith(".scene.gw.py"):
                read += ". Read the bundle's program for its merge mode."
        else:
            param_rows = params_as_written(text, path.parent) or []
            read = (f"as written: no bundle holds this text. greenware build --program {shown(path)} would give "
                    "the values")
        param_rows, families = bounded(param_rows, families)
    note = None
    if not inside and built and source_id and built.source != source_id:
        note = (f"The latest matching study differs from {shown(built.folder)}. "
                f"To continue that bundle's history, inspect source(program={shown(built.folder)!r}, "
                f"params=True) and use its base {built.source}.")
    return SourceResult(program=shown(path), lines=total, source=source_id, edit_note=note,
                        found=[a for a, _ in starts][:50] if find is not None else [],
                        matches=len(starts) if find is not None else 0, excerpts=excerpts, truncated=truncated,
                        params=param_rows, params_read=read, families=families, merge=merge)


class EditResult(BuildResult):
    base: str = Field(description="the source id the edit started from")
    replaced: int = Field(description='how many places were replaced: one a replacement, or each place with "all"')

    def text(self) -> str:
        return f"edited from {self.base[:8]}.. to {self.source[:8]}..   {self.replaced} replaced\n" + super().text()


class SceneEditResult(SceneResult):
    base: str = Field(description="the source id the edit started from")
    replaced: int = Field(description='how many places were replaced: one a replacement, or each place with "all"')

    def text(self) -> str:
        return f"edited from {self.base[:8]}.. to {self.source[:8]}..   {self.replaced} replaced\n" + super().text()


def _write_program(path, raw: bytes) -> None:
    """Replace the file in one rename, keeping its mode and other files in the workspace."""
    import os
    import shutil
    from pathlib import Path
    from greenware.scratch import scratch_directory

    with scratch_directory(prefix=".gw-edit-", parent=path.parent) as directory:
        pending = Path(directory) / path.name
        pending.write_bytes(raw)
        shutil.copymode(path, pending)
        os.replace(pending, path)


@operation("edit", pictures=True)
def edit(program: str, base: str, replacements: list[dict], params: dict | None = None,
         out: str = "out", merge: Literal["material", "group"] | None = None, trust: bool = False) -> EditResult | SceneEditResult:
    """Make exact replacements in a program, starting from a named source id, then build it.

    Each replacement is {"old": text, "new": text}, made in order. Its old text must occur exactly once in the
    program as it then stands, or add "all": true to replace every place it occurs. Either every replacement
    is made or none. The edit is refused if the program has changed since `base`, and outside a workspace,
    where no revision is kept. If the build fails, the program is put back as it was and the failure is
    returned.

    Args:
        program: path of the program, name.gw.py.
        base: the source id the edit starts from, from a build, an edit or source.
        replacements: the replacements, made in order.
        params: values that replace the program's PARAMS, by name, as for build.
        out: folder that holds bundles; the bundle goes in `out/<asset>/`.
        merge: use "group" for group slots or "material" for material batching. When omitted, an existing
            output built from base keeps its merge mode.
        trust: run a program from inside a bundle someone else made, once you have read it.
    """
    from greenware.bundle.storage import path_lock
    from greenware.ops.paths import resolve

    # Edits to the same program compete even if they build to different output folders.
    with path_lock(resolve(program), "program") as path:
        return _edit_locked(str(path), base, replacements, params, out, merge, trust)


def _edit_locked(program: str, base: str, replacements: list[dict], params: dict | None, out: str,
                 merge: Literal["material", "group"] | None, trust: bool) -> EditResult | SceneEditResult:
    from greenware.errors import GreenwareError
    from greenware.ops import revisions
    from greenware.ops.build import build
    from greenware.ops.paths import resolve, shown
    from greenware.ops.table import _replacement_shape, edit_lines, edit_source_step
    from greenware.ops.trust import require_program
    from greenware.record.limits import LIMITS

    path, raw, text = _read(program)
    require_program(path, trust, "edit")  # before anything is written
    rev = revisions.load(path, base)
    if not revisions.matches(path, rev, text):
        if rev.entry == path.name and rev.text == text:
            if rev.assets is not None:
                raise GreenwareError(
                    "PROGRAM_CHANGED", f"{path.name} still matches {base[:8]}.. but a scene input changed or is missing.",
                    "Review the changed assets. Rebuild the unchanged scene with its delivered parameters in the "
                    "same output to continue a verified local history. Check source(history=True) on the bundle, "
                    "then edit from the new source ID.")
            raise GreenwareError(
                "PROGRAM_CHANGED",
                f"{path.name} still matches {base[:8]}.. but a local input changed or is missing.",
                "Compare the imported files and referenced assets with the saved revision. "
                "Keep the original bundle. Building with new inputs can start a new history chain. "
                "Use a separate output for the new build and edit from its reported source ID.")
        raise GreenwareError("PROGRAM_CHANGED", f"{path.name} has changed since {base[:8]}..",
                             "build it, and edit from the source id its report gives")
    if not isinstance(replacements, list) or not replacements:
        raise GreenwareError("BAD_ARGUMENT", "replacements is empty", edit_source_step({"program": shown(path)}))
    if len(replacements) > LIMITS["edit_replacements"]:
        raise GreenwareError("BAD_ARGUMENT", f"over {LIMITS['edit_replacements']} replacements in one edit",
                             "split the edit")
    new, places = text, 0
    for i, r in enumerate(replacements, 1):
        if not _replacement_shape(r):
            raise GreenwareError("BAD_ARGUMENT", f'replacement {i} is not {{"old": text, "new": text}}, with '
                                 '"all": true or false if wanted', edit_source_step({"program": shown(path)}))
        old, put = edit_lines(r["old"]), edit_lines(r["new"])
        if not old:
            raise GreenwareError("BAD_ARGUMENT", f"replacement {i} has no old text",
                                 edit_source_step({"program": shown(path)}))
        if old == put:
            raise GreenwareError("BAD_ARGUMENT", f"replacement {i}'s new text is its old text",
                                 edit_source_step({"program": shown(path)}))
        n = new.count(old)
        if n == 0:
            raise GreenwareError("EDIT_NOT_FOUND", f"replacement {i}: its old text is not in the program"
                                 + (" (after the replacements before it)" if i > 1 else ""),
                                 "read the lines with source and copy them exactly, spaces included. Read files as UTF-8")
        if n > 1 and not r.get("all", False):
            at, lines = new.find(old), []
            while at >= 0 and len(lines) < 10:
                lines.append(str(_line_of(new, at)))
                at = new.find(old, at + len(old))
            raise GreenwareError("EDIT_AMBIGUOUS", f"replacement {i}: its old text occurs {n} times, at lines "
                                 f"{', '.join(lines)}{', ...' if n > 10 else ''}",
                                 'include enough of the lines around it to match once, or set "all": true')
        new = new.replace(old, put)  # once, or every time with "all"
        places += n
    if new == text:
        raise GreenwareError("NO_CHANGE", "the replacements leave the program as it was",
                             "check the new text differs from the old")
    if len(new.encode("utf-8")) > LIMITS["program_bytes"]:
        raise GreenwareError("PROGRAM_TOO_LARGE", f"the edited program is over {LIMITS['program_bytes']} bytes",
                             "split the program, or import shared parts from another file")
    if merge is None:
        asset = path.name.removesuffix(".gw.py")
        merge = "group" if _inherits_group_slots(resolve(out) / asset, asset, base) else "material"
    decoded = raw.decode("utf-8")
    bom = "﻿" if decoded.startswith("﻿") else ""
    eol = "\r\n" if "\r\n" in decoded else "\n"
    written = (bom + new.replace("\n", eol)).encode("utf-8")
    _write_program(path, written)
    try:
        # The program itself was let run above. A scene's assets were not: each asks for trust as build asks.
        from greenware.bundle.history import editing

        with editing(path, base):
            result = build(program=str(path), params=params, out=out, merge=merge,
                           trust=trust or not path.name.endswith(".scene.gw.py"))
    except BaseException as e:
        if path.read_bytes() == written:  # put it back, unless something else has changed it since
            _write_program(path, raw)
            kept = f"{path.name} is back at {base[:8]}.."
        else:
            kept = f"{path.name} was changed by something else during the build, and is left as it is"
        if isinstance(e, GreenwareError):
            step = e.next
            if e.code == "UNTRUSTED_PROGRAM":  # a scene's asset: building again would build what was put back
                step = step.replace("build again with trust=True", "edit again with trust=True")
            raise GreenwareError(e.code, f"{e.message}. The edit was not kept: {kept}",
                                 step or "change the edit as the message says, then edit again") from None
        raise
    if isinstance(result, SceneResult):
        return SceneEditResult(**result.model_dump(), base=base, replaced=places)
    edited = EditResult(**result.model_dump(), base=base, replaced=places).within()
    edited._image_bytes = result._image_bytes
    return edited


def _inherits_group_slots(path: Path, asset: str, base: str) -> bool:
    """Use the sidecar and matching recipe for the mode, even when output geometry needs repair."""
    from greenware.bundle.storage import bundle_session, file_inventory, relative_file
    from greenware.errors import GreenwareError
    from greenware.run.recipe import recipe_matches

    name = f"{asset}.gw.json"
    recipe_name = f"{asset}.recipe.json"
    with bundle_session(path) as folder:
        try:
            raw = relative_file(folder, name).read_bytes()
            side = json.loads(raw)
            if (not isinstance(side, dict) or side.get("greenware") != "sidecar-1"
                    or side.get("asset") != asset or side.get("source") != base or side.get("merge") != "group"
                    or side.get("recipe") != recipe_name):
                return False
            inventory, _ = file_inventory(folder, side.get("files"), asset)
            if inventory.get(name) != hashlib.sha256(raw).hexdigest():
                return False
            recipe = relative_file(folder, recipe_name).read_bytes()
            return (inventory.get(recipe_name) == hashlib.sha256(recipe).hexdigest()
                    and recipe_matches(json.loads(recipe), entry=f"{asset}.gw.py", source=base, merge="group"))
        except (OSError, ValueError):
            return False
        except GreenwareError as error:
            if error.code != "BAD_BUNDLE":
                raise
            return False
