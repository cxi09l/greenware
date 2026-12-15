"""Prepare local Greenware wheels in a fresh directory without publishing anything."""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

if __package__:
    from .check_native import ROOT, build_wheels
else:
    from check_native import ROOT, build_wheels


def prepare(out: Path, *, python_only=False):
    destination = out.expanduser().resolve()
    if destination.is_relative_to((ROOT / "dist").resolve()):
        raise SystemExit("Choose a local output directory outside dist/")
    if destination.exists():
        raise SystemExit(f"Output already exists: {destination}. Choose a fresh directory.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".greenware-build-", dir=destination.parent) as folder:
        work = Path(folder)
        wheels, _ = build_wheels(work, python_only=python_only)
        ready = work / "ready"
        ready.mkdir()
        for wheel in wheels:
            shutil.copyfile(wheel, ready / wheel.name)
        ready.rename(destination)
        for wheel in wheels:
            print(destination / wheel.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "out/wheels", help="fresh local wheel directory")
    parser.add_argument("--python-only", action="store_true", help="build the portable fallback without Rust")
    args = parser.parse_args()
    prepare(args.out, python_only=args.python_only)
