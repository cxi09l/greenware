"""Whether a program may run. A bundle carries its program, and a bundle can come from anyone: its program runs only
where its user has built it already, or the caller says to trust it (M1-54).

The short list in the caller's own folder (`~/.greenware/built.txt`) records source ids this user has built.
If that file is unavailable, a workspace revision also needs an owner-side record for this exact workspace.

Two limits. A program edited by hand beside its own bundle asks for trust, because the bundle no longer says what it
is. A bundle put loose in the caller's own programs folder counts as the caller's.

Explicit approvals are local to the owner's workspace. An unapproved bundle can run in a prepared Docker
image with staged inputs. Only a person's own programs and explicitly trusted code run natively."""
from __future__ import annotations

import os
from importlib.machinery import all_suffixes
from pathlib import Path

from greenware.errors import GreenwareError

_built: set[str] = set()  # the source ids this process has built, for when the list cannot be written
_RECORD_BYTES = 1_000_000  # about 15,000 builds: past it, the older half is forgotten


def remember(source: str) -> list[str]:
    _built.add(source)
    _write_down(source)
    if not _written_down(source):
        # A workspace can recover when built.txt itself is unusable. A copy of
        # someone else's workspace must not be able to grant execution.
        try:
            proof = _workspace_proof(source)
            if proof:
                proof.parent.mkdir(parents=True, exist_ok=True)
                proof.touch()
                return []
        except (OSError, ValueError, RuntimeError):
            pass
        return ["Greenware could not save the local build record under your user account. "
                "A later check may ask you to review this program again. Check write access to ~/.greenware."]
    return []


def _record() -> Path:
    from greenware.ops.revisions import workspace_of

    named = os.environ.get("GREENWARE_BUILT_LIST")
    if not named:
        return Path.home() / ".greenware" / "built.txt"
    record = Path(named)
    if not record.is_absolute() or workspace_of(record) is not None:
        raise ValueError("The build record needs an absolute path outside project workspaces.")
    return record


def probe_record() -> str | None:
    """Exercise the owner's real lock and directory without approving any program."""
    from tempfile import TemporaryFile
    from greenware.bundle.storage import path_lock

    try:
        record = _record()
        record.parent.mkdir(parents=True, exist_ok=True)
        with path_lock(record, "built"):
            if record.exists():
                if not record.is_file():
                    raise OSError
                with record.open("r+b") as stream:
                    for chunk in iter(lambda: stream.read(65536), b""):
                        chunk.decode("ascii")
            else:
                with TemporaryFile(dir=record.parent) as probe:
                    probe.write(b"probe")
    except (GreenwareError, OSError, RuntimeError, ValueError):
        return ("Cannot save a local build record. Allow the client to write its private Greenware "
                "state directory at an absolute path outside the project, then retry. Keep source review enabled.")
    return None


def _write_down(source: str) -> None:
    """Best effort: with no list, the next process may ask for trust, and nothing else changes."""
    from greenware.bundle.storage import path_lock

    try:
        path = _record()
        if _written_down(source):
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with path_lock(path, "built"):
            if path.exists() and path.stat().st_size > _RECORD_BYTES:
                lines = path.read_text(encoding="ascii").splitlines()
                path.write_text("\n".join(lines[len(lines) // 2:]) + "\n", encoding="ascii", newline="\n")
            with path.open("a", encoding="ascii", newline="\n") as out:
                out.write(source + "\n")
    except (GreenwareError, OSError, ValueError, RuntimeError):  # RuntimeError: no home folder
        pass


def _written_down(source: str) -> bool:
    try:
        return source in _record().read_text(encoding="ascii").splitlines()
    except (OSError, ValueError, RuntimeError):
        return False


def _workspace_proof(source):
    from hashlib import sha256
    from greenware.ops.revisions import revisions_dir

    kept = revisions_dir(Path.cwd() / "here")
    if kept is None or len(source) != 64 or not all(c in "0123456789abcdef" for c in source):
        return None
    if not (kept / source / "revision.json").is_file():
        return None
    workspace = sha256(os.fsencode(os.path.normcase(kept.resolve()))).hexdigest()
    return _record().parent / "workspace-builds" / workspace / source


def _built_here(source: str) -> bool:
    """Never by the bundle's own workspace: a received one could carry its own list."""
    if source in _built or _written_down(source):
        return True
    try:
        proof = _workspace_proof(source)
        return proof is not None and proof.is_file()
    except (OSError, ValueError, RuntimeError):
        return False


def _refuse(program: Path, what: str, step: str, others: list[str]) -> GreenwareError:
    from greenware.ops.paths import shown

    place = shown(program)
    named = ", ".join(others[:5]) + (f" and {len(others) - 5} more" if len(others) > 5 else "")
    return GreenwareError(
        "UNTRUSTED_PROGRAM",
        f"Greenware cannot verify a local build of {program.name}. A build record may be missing or inaccessible. "
        f"{what} would run it as ordinary Python "
        "with your rights" + (f". The bundle's folder holds other code too: {named}" if others else ""),
        f"read it first with source(program={place!r}) (on the command line, greenware source --program {place!r})"
        + (", and read the other code as text. " if others else ". ") + step)


def _policy(folder, snap):
    from greenware.ops.permissions import allowed
    from greenware.run.isolate import configured

    if allowed(folder, snap):
        snap.isolated = False
        return snap
    if configured():
        return snap
    return None


def require_source(source: str, program: Path, trust: bool, staged: Path | None = None):
    """Before `check` rebuilds a bundle from its own copy of the program: `source` is the id that copy has been
    verified to have."""
    if not trust and not _built_here(source):
        if staged is not None:
            from greenware.ops.permissions import Snapshot
            selected = _policy(program.parent, Snapshot(None, staged, source, program.name))
            if selected is not None:
                return selected
        raise _refuse(program, "check", "Then, if you trust it, check again with trust=True (--trust)",
                      _code(program.parent, {program.name}))


def _bundle_of(program: Path) -> Path | None:
    """The bundle's folder a program is in, or None. The caller's own programs folder is not one, whatever lies in
    or above it, and the search stops at the caller's workspace or home folder."""
    from greenware.ops.revisions import workspace_of

    workspace = workspace_of(Path.cwd() / "here")
    for folder in program.parents:
        if workspace is not None and folder == workspace / "programs" or folder == Path.home():
            return None
        if any(folder.glob("*.gw.json")):
            return folder
        if folder == workspace:
            return None
    return None


def _code(folder: Path, known: set[str]) -> list[str]:
    """The files in a bundle's folder that Python could import, the known ones apart, and every link, which Python
    would follow. A program runs with its folder first on the import path, so a file there can stand in for any
    module it imports. What either Windows or Linux would import counts on both, for a bundle travels."""
    suffixes = tuple({*all_suffixes(), ".py", ".pyw", ".pyc", ".pyo", ".pyd", ".so", ".dll", ".dylib"})
    found = {p.relative_to(folder).as_posix(): p.is_symlink() for p in folder.rglob("*")
             if p.is_symlink() or p.name.lower().endswith(suffixes)}
    return sorted(name for name, link in found.items() if link or name not in known)


def _inputs_built_here(program: Path, folder: Path) -> set[str] | None:
    """The files a bundle's program is made of, when the bundle holds just what this user built; None otherwise."""
    from greenware.ops.permissions import snapshot

    try:
        review = snapshot(folder)
        try:
            if program != folder / review.entry or not _built_here(review.source):
                return None
            return set(review.members())
        finally:
            review.temp.cleanup()
    except (GreenwareError, OSError):
        return None


def _untrusted(program: Path) -> tuple[Path, list[str]] | None:
    """The folder of the bundle a program is in, and the other code there, when the program needs trust to run: unless
    this user built that bundle's program and its folder holds no other code. None when it needs none."""
    folder = _bundle_of(program)
    if folder is None:
        return None
    known = _inputs_built_here(program, folder)
    others = _code(folder, known or {program.relative_to(folder).as_posix()})
    return None if known is not None and not others else (folder, others)


def _received(program, folder):
    from greenware.ops.permissions import _decisions, snapshot
    from greenware.run.isolate import configured

    if not configured() and not any(_decisions().values()):
        return None
    try:
        snap = snapshot(folder)
    except GreenwareError:
        # Incomplete bundles still need trust. A scene reports them all together.
        return None
    if program == folder / snap.entry and (selected := _policy(folder, snap)) is not None:
        return selected
    snap.temp.cleanup()
    return None


def require_program(program: Path, trust: bool, what: str):
    """Before a program runs from its path: one inside a bundle's folder may need trust."""
    if trust and what == "edit":
        return None  # permission to edit the original, not to promote it to the global builds list
    found = _untrusted(program)
    if found is not None:
        if trust:
            from greenware.ops.permissions import Snapshot, snapshot
            try:
                reviewed = snapshot(found[0])
            except (GreenwareError, OSError):
                reviewed = None
            if reviewed is not None:
                if program == found[0] / reviewed.entry:
                    reviewed.isolated = False
                    reviewed.pending = reviewed.revision()
                    return reviewed
                reviewed.temp.cleanup()
            # A personal, explicitly trusted working file may sit beside a stray
            # sidecar. There is no verifiable revision to remember in that case.
            return Snapshot(None, program.parent, "", program.name, isolated=False)
        # Editing a received bundle in place still requires an explicit decision.
        if what != "edit" and (selected := _received(program, found[0])) is not None:
            return selected
        raise _refuse(program, what, "Then, if you trust it, copy it and the files it reads into your workspace's programs "
                                     f"folder and build it there, or {what} again with trust=True (--trust)", found[1])


NAMED = 20  # of a scene's programs that need trust, those the refusal names: the rest are counted


def require_assets(programs: list[Path], trust: bool, what: str) -> None:
    """Before any of a scene's assets runs: one refusal for every program that needs trust, since trust lets them all
    run. A copy in the caller's own folder is no step here, for the scene would still name the first."""
    from greenware.ops.paths import shown

    found = {} if trust else {p: need for p in dict.fromkeys(programs) if (need := _untrusted(p)) is not None}
    if what != "edit":
        for path, (folder, _) in tuple(found.items()):
            if (checked := _received(path, folder)) is not None:
                checked.temp.cleanup()
                del found[path]
    if not found:
        return
    if len(found) == 1:
        ((program, (_, others)),) = found.items()
        raise _refuse(program, what, f"Then, if you trust it, {what} again with trust=True (--trust)", others)
    names = [shown(p) for p in found]
    more = f" and {len(names) - NAMED} more" if len(names) > NAMED else ""
    others = sorted({shown(folder / n) for folder, rows in found.values() for n in rows} - set(names))
    beside = f" and {len(others) - 5} more" if len(others) > 5 else ""
    raise GreenwareError(
        "UNTRUSTED_PROGRAM",
        f"The scene places {len(names)} programs without verified local build records. {what} would run them as "
        f"ordinary Python with your rights: {', '.join(names[:NAMED])}{more}"
        + (f". Their folders hold other code too: {', '.join(others[:5])}{beside}" if others else ""),
        f"read every one of the {len(names)} first, each as source(program={names[0]!r}) reads its first (on the command "
        f"line, greenware source --program {names[0]!r})" + (", and the other code as text. " if others else ". ")
        + f"Then, if you trust them all, {what} again with trust=True (--trust)")
