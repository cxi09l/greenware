"""Keep raw evidence outside Git, with a verified manifest of its digests.

    python scripts/retain.py <source folder> <destination folder>
    python scripts/retain.py verify <folder>

The first copies the source tree to a new destination folder, writes MANIFEST.sha256 there (one line per
file: its SHA-256, two spaces, its path from the folder with forward slashes, sorted by path), checks every
copy against its source, and prints one JSON line to paste into an evidence README:
{"location": "~/...", "files": N, "bytes": N, "manifest_sha256": "..."}. A copy that differs leaves no
destination behind.

`verify` hashes the folder again against its manifest and exits 1, naming each missing, changed or extra file.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

MANIFEST = "MANIFEST.sha256"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def manifest_text(digests: dict[str, str]) -> bytes:
    return "".join(f"{digests[name]}  {name}\n" for name in sorted(digests)).encode("utf-8")


def read_manifest(folder: Path) -> dict[str, str]:
    rows = {}
    for number, line in enumerate((folder / MANIFEST).read_text(encoding="utf-8").splitlines(), 1):
        digest, sep, name = line.partition("  ")
        if not sep or len(digest) != 64 or not name or name in rows:
            raise ValueError(f"{MANIFEST} line {number} is not '<sha256>  <path>'")
        rows[name] = digest
    return rows


def tree_files(folder: Path) -> list[Path]:
    """Every file under folder, by its path from the folder, leaving out the manifest at its top."""
    out = []
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"{path.relative_to(folder).as_posix()} is a link; keep the file itself")
        if path.is_file() and path != folder / MANIFEST:
            out.append(path)
    return out


def home_written(path: Path) -> str:
    """The path with the home folder written as ~, so no personal path goes into the repository."""
    path = path.resolve()
    try:
        return "~/" + path.relative_to(Path.home().resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def retain(source: Path, destination: Path, copy=shutil.copy2) -> dict:
    source, destination = source.resolve(), destination.resolve()
    if not source.is_dir():
        raise ValueError(f"{source} is not a folder")
    if destination.exists():
        raise ValueError(f"{destination} already exists; give a new folder")
    if destination == source or source in destination.parents:
        raise ValueError("the destination must be outside the source")
    files = tree_files(source)
    if any(p.relative_to(source).as_posix() == MANIFEST for p in files):
        raise ValueError(f"the source already has a {MANIFEST} at its top")
    destination.parent.mkdir(parents=True, exist_ok=True)
    digests, total = {}, 0
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".retain-") as stage:
        staged = Path(stage) / "tree"
        for path in files:
            name = path.relative_to(source).as_posix()
            want = file_sha256(path)
            target = staged / name
            target.parent.mkdir(parents=True, exist_ok=True)
            copy(path, target)
            got = file_sha256(target)
            if got != want:
                raise RuntimeError(f"the copy of {name} differs from its source ({got} is not {want})")
            digests[name] = want
            total += target.stat().st_size
        staged.mkdir(parents=True, exist_ok=True)
        (staged / MANIFEST).write_bytes(manifest_text(digests))
        staged.rename(destination)
    return {"location": home_written(destination), "files": len(digests), "bytes": total,
            "manifest_sha256": file_sha256(destination / MANIFEST)}


def verify(folder: Path) -> list[str]:
    """What differs from the manifest: one line per missing, changed or extra file. Empty when all agree."""
    folder = folder.resolve()
    listed = read_manifest(folder)
    present = {p.relative_to(folder).as_posix(): p for p in tree_files(folder)}
    problems = []
    for name in sorted(listed.keys() | present.keys()):
        if name not in present:
            problems.append(f"missing: {name}")
        elif name not in listed:
            problems.append(f"extra: {name}")
        elif file_sha256(present[name]) != listed[name]:
            problems.append(f"changed: {name}")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "verify":
        try:
            problems = verify(Path(argv[1]))
        except (OSError, ValueError) as e:
            print(f"cannot verify: {e}", file=sys.stderr)
            return 2
        for line in problems:
            print(line)
        if not problems:
            print(f"ok: every file matches {MANIFEST}")
        return 1 if problems else 0
    if len(argv) == 2:
        try:
            print(json.dumps(retain(Path(argv[0]), Path(argv[1]))))
        except (OSError, ValueError, RuntimeError) as e:
            print(f"not retained: {e}", file=sys.stderr)
            return 1
        return 0
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
