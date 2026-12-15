"""Assemble Greenware's distributable importers from the repository.

    python scripts/package_importers.py [--out out/importers] [--sync | --check] [--no-npm] [--importers <folder>]

Two importers load the shared Python helpers in importers/shared: Blender's add-on, greenware_blender, and
Unreal's greenware_unreal. Each package carries its own copy of every helper and loads it by relative import, so
the folder a user installs is the folder the tests run.

- `--sync` copies every helper in importers/shared into each package. Run it after changing a helper.
- `--check` reports any package whose copies differ from importers/shared, and changes nothing.
- With neither, after the same check, it writes to --out (out/importers by default):
  - greenware-blender.zip, to install in Blender's preferences;
  - greenware-unreal/greenware_unreal, to put in a project's Content/Python;
  - greenware-three-<version>.tgz, from `npm pack`, unless --no-npm.
  Existing packages with matching contents are reused. A conflict requires a new output folder.
  It never writes into dist/ and it publishes nothing.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import zipfile
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = (("greenware-blender", "greenware_blender"), ("greenware-unreal", "greenware_unreal"))


def helpers(importers: Path) -> list[Path]:
    """Every shared helper, found by glob so a new one is never left out."""
    found = sorted((importers / "shared").glob("*.py"))
    if not found:
        raise SystemExit(f"no helpers in {importers / 'shared'}")
    return found


def drift(importers: Path) -> list[str]:
    """Each package copy that is missing or differs from its source."""
    out = []
    for folder, package in PACKAGES:
        for source in helpers(importers):
            copy = importers / folder / package / source.name
            if not copy.is_file():
                out.append(f"{folder}/{package}/{source.name} is missing")
            elif copy.read_bytes() != source.read_bytes():
                out.append(f"{folder}/{package}/{source.name} differs from shared/{source.name}")
    return out


def sync(importers: Path) -> None:
    for folder, package in PACKAGES:
        for source in helpers(importers):
            shutil.copyfile(source, importers / folder / package / source.name)


def _files(importers: Path, package: Path, members: list[str]) -> list[Path]:
    """Follow the installed kit's allowlist, even for an editable --importers override."""
    prefix = "importers/" + package.relative_to(importers).as_posix() + "/"
    paths = [package / name.removeprefix(prefix) for name in members if name.startswith(prefix)]
    if not paths or not package.resolve().is_relative_to(importers.resolve()):
        raise SystemExit(f"No reviewed files for {package}")
    for path in paths:
        if not path.is_file() or not path.resolve().is_relative_to(package.resolve()):
            raise SystemExit(f"Missing or external helper {path}")
    return paths


def _same_or_within(a: Path, b: Path) -> bool:
    """Whether `a` is `b` or inside it, after resolving links and `..`, and ignoring case where paths do (Windows)."""
    a_, b_ = os.path.normcase(a.resolve()), os.path.normcase(b.resolve())
    return a_ == b_ or a_.startswith(b_.rstrip(os.sep) + os.sep)


def _refuse_overlap(importers: Path, out: Path) -> None:
    """The output folder, and each folder and file written in it, must be apart from what is packed and from dist/:
    a link beneath the output could lead back into either."""
    places = (("the importers it packs", importers), ("dist/, which holds the uploaded placeholder", ROOT / "dist"))
    for target in (out, *_destinations(out)):
        for name, place in places:
            if _same_or_within(target, place) or _same_or_within(place, target):
                raise SystemExit(f"--out {out} overlaps {name} at {target}: write the importers somewhere else")


def _destinations(out: Path) -> list[Path]:
    """Package roots checked for overlap before generating the individual files."""
    return [out / "greenware-blender.zip", out / "greenware-unreal", out / "greenware-unreal" / "greenware_unreal"]


def write(importers: Path, out: Path, npm: bool) -> list[Path]:
    _refuse_overlap(importers, out)
    with zipfile.ZipFile(ROOT / "src/greenware/engine-resources.zip") as snapshot:
        members = snapshot.namelist()
        notices = {name: snapshot.read(name) for name in ("LICENSE", "NOTICE")}
    blender = importers / "greenware-blender" / "greenware_blender"
    archive = BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        for f in _files(importers, blender, members):
            # Same fixed metadata as the installed 'greenware importers' operation.
            entry = zipfile.ZipInfo(f"greenware_blender/{f.relative_to(blender).as_posix()}")
            entry.external_attr = 0o100644 << 16
            entry.create_system = 3
            z.writestr(entry, f.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    unreal = out / "greenware-unreal" / "greenware_unreal"
    source = importers / "greenware-unreal" / "greenware_unreal"
    made = [out / "greenware-blender.zip", unreal]
    files = {made[0]: archive.getvalue()}
    files.update((unreal / f.relative_to(source), f.read_bytes()) for f in _files(importers, source, members))
    files.update((unreal / name, text) for name, text in notices.items())
    if npm:
        exe = shutil.which("npm")
        if not exe:
            raise SystemExit("npm is not on the path; give --no-npm to skip the three.js package")
        with TemporaryDirectory(prefix="greenware-pack-") as tmp:
            three = importers / "greenware-three"
            staged = Path(tmp) / three.name
            for path in _files(importers, three, members):
                if path.name == "receipt.html":
                    continue
                dest = staged / path.relative_to(three)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(path.read_bytes())
            for name, data in notices.items():
                (staged / name).write_bytes(data)
            packed = subprocess.run([exe, "pack", "--ignore-scripts", str(staged),
                                     "--pack-destination", tmp], capture_output=True, text=True)
            if packed.returncode != 0:
                raise SystemExit(packed.stdout + packed.stderr)
            archives = list(Path(tmp).glob("*.tgz"))
            if len(archives) != 1 or not archives[0].is_file() or archives[0].is_symlink():
                raise SystemExit("npm pack did not create a single three.js package")
            made.append(out / archives[0].name)
            files[made[-1]] = archives[0].read_bytes()

    # Refuse the whole set before adding any missing file. Never remove a project helper.
    pending = {}
    for dest, data in files.items():
        if (not dest.resolve().is_relative_to(out.resolve())
                or any(p.exists() and not p.is_dir() for p in dest.parents)
                or (os.path.lexists(dest) and (not dest.is_file() or dest.read_bytes() != data))):
            raise SystemExit(f"{dest} conflicts with an existing file. Choose another --out folder.")
        if not dest.exists():
            pending[dest] = data
    created = []
    try:
        for dest, data in pending.items():
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as output:
                created.append(dest)
                output.write(data)
    except OSError as e:
        for dest in reversed(created):
            dest.unlink(missing_ok=True)
        raise SystemExit(f"Cannot write the packages: {e}. Choose a writable --out folder.") from e
    return made


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "out" / "importers")
    parser.add_argument("--importers", type=Path, default=ROOT / "importers")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sync", action="store_true", help="copy the shared helpers into each package")
    mode.add_argument("--check", action="store_true", help="report copies that differ; change nothing")
    parser.add_argument("--no-npm", action="store_true", help="skip the three.js package")
    args = parser.parse_args(argv)
    if args.sync:
        sync(args.importers)
        print(f"copied {len(helpers(args.importers))} helpers into {len(PACKAGES)} packages")
        return 0
    problems = drift(args.importers)
    for p in problems:
        print(p)
    if problems:
        print("run scripts/package_importers.py --sync to copy importers/shared into the packages")
        return 1
    if args.check:
        print("every package's helpers match importers/shared")
        return 0
    for path in write(args.importers, args.out, not args.no_npm):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
