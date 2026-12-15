"""Print the fingerprint, source id and output id of test programs built with plain values, as
tests/test_declared_params.py pins them in ON_MAIN (MS-16).

Run it with main's code when a later feature changes the sidecar of every bundle on purpose, and paste what it prints
over ON_MAIN. From a checkout of main, under the drawing lock:

    .venv/Scripts/python.exe scripts/one_at_a_time.py --shared .venv/Scripts/python.exe scripts/plain_bundle_ids.py

It builds copies of tests/programs in a new temporary folder, which it leaves for you to look at, and keeps its
own list of built programs there: nothing is added to the user's ~/.greenware/built.txt.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

PROGRAMS = ("box", "potted", "figure", "mallotus")


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    work = Path(tempfile.mkdtemp(prefix="gw-plain-ids-"))
    os.environ["GREENWARE_BUILT_LIST"] = str(work / "built.txt")
    shutil.copytree(root / "tests" / "programs", work / "programs")
    os.chdir(work)
    import greenware

    found = {}
    for name in PROGRAMS:
        greenware.build(program=f"programs/{name}.gw.py", out="out")
        side = json.loads((work / "out" / name / f"{name}.gw.json").read_text(encoding="utf-8"))
        found[name] = {key: side[key] for key in ("fingerprint", "source", "output_id")}
    print(f"# built by {greenware.__file__} in {work}", file=sys.stderr)
    print("ON_MAIN = " + json.dumps(found, indent=4))
    return 0


if __name__ == "__main__":
    sys.exit(main())
