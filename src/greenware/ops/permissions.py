"""Local trust decisions for a verified bundle. Self-reported author names convey no rights."""
from __future__ import annotations

import ast
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from pydantic import BaseModel

from greenware.errors import GreenwareError

_DOMAIN = b"greenware-program-v1\0"
_LIMIT = 256 << 20


def _bad(message):
    return GreenwareError("BAD_TRUST", message, "Run greenware trust --bundle <folder> and review the current files.")


@dataclass
class Snapshot:
    """Keep a private copy alive until recipe capture and every placed program finish."""
    temp: TemporaryDirectory | None
    path: Path
    source: str
    entry: str
    isolated: bool = True
    pending: str | None = None  # exact snapshot approved by a direct build, never by a placement
    original: Path | None = None  # for verified local edit history only, never the path executed

    def members(self):
        total = 0
        rows = {}
        for file in sorted(self.path.rglob("*")):
            if not file.is_file():
                continue
            name = file.relative_to(self.path).as_posix()
            total += file.stat().st_size
            if len(rows) >= 4096 or total > _LIMIT:
                raise _bad("The review exceeds 4096 files or 256 MiB.")
            rows[name] = hashlib.sha256(file.read_bytes()).hexdigest()
        return rows

    def revision(self):
        # The source id includes parameter values but deliberately excludes a script lock.
        # Grant permission to exact file bytes, including every lock and the entry name.
        from greenware.bundle.ids import canonical_json
        return hashlib.sha256(_DOMAIN + canonical_json([self.source, self.entry, self.members()])).hexdigest()


def snapshot(folder: Path) -> Snapshot:
    from greenware.bundle.read import header
    from greenware.bundle.storage import bundle_session, relative_file
    from greenware.ops.check import _verified_recipe
    from greenware.record.received import Inputs

    temp = TemporaryDirectory(prefix="gw-reviewed-")
    root = Path(temp.name).resolve()
    try:
        if any(folder.glob("*.scene.gw.json")):
            from greenware.ops.scene_ops import verified_programs
            with bundle_session(folder, recover=False) as held:
                names = list(held.glob("*.scene.gw.json"))
                if len(names) != 1:
                    raise _bad("Expected one scene.")
                scene = names[0].name.removesuffix(".scene.gw.json")
                _, record, entry = verified_programs(held, scene, root, inputs_only=True)
                source = record["source"]
        else:
            with bundle_session(folder, recover=False) as held:
                budget = Inputs()
                found = header(held, inputs=budget)
                if "runtime" in found.sidecar:
                    raise _bad("The runtime copy has no program to review.")
                entry = _verified_recipe(found, root, inputs=budget, inventory=found.inventory)[0]
                source = found.sidecar["source"]
        if not relative_file(root, entry).is_file():
            raise _bad("The bundle has no program to review.")
        return Snapshot(temp, root, source, entry, original=folder / entry)
    except (OSError, AttributeError, KeyError, IndexError, TypeError, ValueError, RecursionError):
        temp.cleanup()
        raise _bad("The bundle's source inventory is incomplete or invalid.") from None
    except BaseException:
        temp.cleanup()
        raise


def _authority():
    # A bundle may carry its own fake workspace. Anchor the grants outside the workspace,
    # keyed by its resolved path. Keep a readable local copy for the workspace owner.
    from greenware.ops.revisions import workspace_of
    from greenware.ops.trust import _record

    root = workspace_of(Path.cwd().resolve() / "_")
    if root is None:
        return None
    key = hashlib.sha256(os.fsencode(os.path.normcase(root.resolve()))).hexdigest()
    return _record().parent / "approvals" / (key + ".json"), root / ".greenware" / "approvals.json"


def _decisions():
    pair = _authority()
    if pair:
        anchor, local = pair
        try:
            if max(anchor.stat().st_size, local.stat().st_size) <= 1 << 20:
                contents = anchor.read_bytes()
                if contents == local.read_bytes():
                    parsed = json.loads(contents)
                    if (isinstance(parsed, dict) and set(parsed) == {"revisions", "authors"}
                            and all(isinstance(rows, list) and all(isinstance(x, str) for x in rows)
                                    for rows in parsed.values())):
                        return parsed
        except (OSError, ValueError, RecursionError):
            pass
    return {"revisions": [], "authors": []}


def _store(kind, value, *, forget):
    from greenware.bundle.storage import path_lock
    import tempfile

    paths = _authority()
    if not paths:
        raise _bad("To record a decision, run this command in your own initialized workspace.")
    anchor, local = paths
    if local.parent.is_symlink() or local.parent.resolve() != local.parent:
        raise _bad("The workspace settings folder must be a plain local folder.")
    try:
        anchor.parent.mkdir(parents=True, exist_ok=True)
        with path_lock(anchor, "approval"):
            decisions = _decisions()
            items = set(decisions[kind])
            if forget:
                items.discard(value)
            else:
                items.add(value)
            decisions[kind] = sorted(items)
            data = json.dumps(decisions, sort_keys=True, indent=2).encode("ascii") + b"\n"
            if len(data) > 1 << 20:
                raise _bad("The workspace approval list is full.")
            for target in (local, anchor):
                with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
                    staged = Path(tmp) / "decisions.json"
                    staged.write_bytes(data)
                    os.replace(staged, target)
    except OSError:
        raise _bad("The workspace approvals could not be saved.") from None


def after_build(execution):
    """A direct trusted build lets a scene in this workspace use the same received program."""
    if execution.pending and _authority():
        try:
            _store("revisions", execution.pending, forget=False)
        except GreenwareError:
            # The finished build is still usable, and the next use asks for permission again.
            return ["The workspace could not remember this trusted revision. Review it again before using it."]
    return []


def signature(folder: Path, revision: str) -> str | None:
    """Only a verified detached signature can match an approved Ed25519 public key."""
    from greenware.bundle.storage import relative_file

    path = folder / "greenware.signature.json"
    if not path.is_file():
        return None
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        with relative_file(folder, path.name).open("rb") as stream:
            item = json.loads(stream.read(2049))
            if stream.read(1):
                raise ValueError
        key = bytes.fromhex(item["public_key"])
        Ed25519PublicKey.from_public_bytes(key).verify(
            bytes.fromhex(item["signature"]), _DOMAIN + bytes.fromhex(revision))
        return hashlib.sha256(key).hexdigest()
    except (InvalidSignature, ValueError, KeyError, TypeError, OSError, RecursionError):
        raise _bad("The detached author signature does not verify this exact revision.") from None


def allowed(folder, snap):
    approvals = _decisions()
    revision = snap.revision()
    author = signature(folder, revision)
    return revision in approvals["revisions"] or bool(author and author in approvals["authors"])


class Review(BaseModel):
    source: str
    revision: str
    program: str
    files: dict[str, str]
    imports: dict[str, list[str]]
    requirements: dict[str, list[str]]
    author: str | None
    approved: bool
    runtime: str

    def text(self):
        lines = [f"Program {self.program}", f"Revision {self.revision}",
                 f"Verified author key {self.author}" if self.author else "Unsigned program",
                 f"Workspace approval {'yes' if self.approved else 'no'}", f"Execution {self.runtime}"]
        for name, digest in self.files.items():
            lines.append(f"{digest}  {name}")
            for table, label in [(self.imports, "imports"), (self.requirements, "dependencies")]:
                if table.get(name):
                    lines.append(f"  {label}  " + ", ".join(table[name]))
        lines.append("Static imports can omit dynamic code. Read each source before granting native access.")
        return "\n".join(lines)


class PackageReport(BaseModel):
    program: str
    lock: str
    packages: dict[str, str]

    def text(self):
        return f"Prepared {self.program} from {self.lock}\n" + "\n".join(
            f"{k} {v}" for k, v in sorted(self.packages.items()))


def packages(*, program: str, fetch: bool = False) -> PackageReport:
    """Prepare a trusted local program's locked wheels without executing it.

    Args:
        program: a reviewed .gw.py file with an adjacent uv script lock.
        fetch: allow uv to fetch pinned wheels after checking the lock.
    """
    from greenware.ops.paths import resolve, shown
    from greenware.run.packages import locked, versions, _bad as lock_error
    from greenware.run.recipe import declared_inputs

    path = resolve(program)
    try:
        script, declared = declared_inputs(path, path.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError):
        raise lock_error("The program or its script metadata could not be read.") from None
    lock = declared.get(path.name + ".lock")
    dest = locked(script, lock, fetch=fetch, prepare=True)
    if dest is None:
        raise lock_error("Expected inline requirements and a script lock beside the program.")
    return PackageReport(program=shown(path), lock=hashlib.sha256(lock).hexdigest(),
                         packages=versions(dest))


def trust(*, bundle: str, revision: str | None = None, author: str | None = None, forget: bool = False) -> Review:
    """Review a bundle without running it. Optionally approve its exact files or verified signing key.

    Args:
        bundle: the bundle folder to inspect.
        revision: grant native execution for the exact revision digest in the report.
        author: grant native execution for this verified public key fingerprint after checking it independently.
        forget: remove the named workspace grant.
    """
    from greenware.ops.paths import resolve
    from greenware.ops.trust import _built_here
    from greenware.run.isolate import configured
    from greenware.run.recipe import _script_metadata

    folder = resolve(bundle)
    if (revision is not None and author is not None) or (forget and revision is None and author is None):
        raise _bad("Select one revision or one author for a decision.")
    snap = snapshot(folder)
    try:
        files = snap.members()
        identity = snap.revision()
        verified = signature(folder, identity)
        imports, requirements = {}, {}
        for name in files:
            if not name.endswith(".py"):
                continue
            file = snap.path / name
            if file.stat().st_size > 4 << 20:
                raise _bad("A program is over 4 MiB. Review the source separately.")
            try:
                source = file.read_text(encoding="utf-8-sig")
                nodes = ast.walk(ast.parse(source))
                seen = set()
                for node in nodes:
                    if isinstance(node, ast.Import):
                        seen.update(a.name for a in node.names)
                    elif isinstance(node, ast.ImportFrom):
                        seen.add("." * node.level + (node.module or ""))
                imports[name] = sorted(seen)
                deps = _script_metadata(source).get("dependencies", [])
                if not isinstance(deps, list) or not all(isinstance(dep, str) for dep in deps):
                    raise _bad(f"Invalid requirements in {name}.")
                requirements[name] = deps
            except (ValueError, SyntaxError, RecursionError):
                raise _bad(f"Cannot read imports from {name}.") from None
        if revision is not None or author is not None:
            value, current = (revision, identity) if revision is not None else (author, verified)
            if value != current or not re.fullmatch("[0-9a-f]{64}", value):
                raise _bad("The approval does not match this revision or a verified signing key.")
            _store("revisions" if revision is not None else "authors", value, forget=forget)
        approved = allowed(folder, snap)
        mode = ("native" if approved or _built_here(snap.source) else
                "docker" if configured() else "refused without a prepared runtime")
        return Review(source=snap.source, revision=identity, program=snap.entry, files=files, imports=imports,
                      requirements=requirements, author=verified, approved=approved, runtime=mode)
    finally:
        snap.temp.cleanup()
