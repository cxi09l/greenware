"""Reproducibility and error reporting in fresh processes.

Two fresh processes give the same bytes for a Boolean, a sweep and an asset with far levels; and each way a program
can fail has its own code."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from greenware.run import native
from helpers.three_ways import cli_args, sdk

HEAD = "from greenware import Asset, box, cut, cylinder, drop, stem, sweep\n\ndef build(p):\n    a = Asset('thing')\n"
SHAPES = {
    "a Boolean": "    a.part(cut(box(.4, .3, .2), cylinder(.06, .5, at=(0, 0, -.25))), group='g', material='wood')\n",
    "a sweep": "    a.part(sweep((.04, .02), [(0, 0, 0), (0, 0, .3), (.2, 0, .5)], twist=40), group='g', material='metal')\n",
    "far levels": ("    a.part(cylinder(.1, .3), group='keep', material='stone')\n"
                   "    for i in range(6):\n"
                   "        a.part(stem(.05, .01, at=(.12, .03 * i, .1)), group='bits', material='wood')\n"
                   "        a.part(box(.01, .01, .01, at=(-.12, .03 * i, .1)), group='specks', material='wood')\n"
                   "    a.levels(bits='thin', specks=drop(from_level=1))\n"),
}


def _built(out: str, seed: str) -> dict[str, bytes]:
    proc = subprocess.run(cli_args("build", program="thing.gw.py", out=out), capture_output=True, text=True,
                          env={**os.environ, "PYTHONHASHSEED": seed}, check=True)
    folder = Path(json.loads(proc.stdout.splitlines()[-1])["bundle"])
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.suffix != ".png" and ".files." not in p.name}


@pytest.mark.parametrize("shape", SHAPES)
def test_two_fresh_processes_give_the_same_bytes(tmp_path, monkeypatch, shape):
    monkeypatch.chdir(tmp_path)
    Path("thing.gw.py").write_text(HEAD + SHAPES[shape] + "    return a\n", encoding="utf-8")
    one, two = _built("one", "1"), _built("two", "2")
    assert "thing.glb" in one and set(one) == set(two)
    assert [n for n in one if one[n] != two[n]] == []
    if shape == "far levels":
        assert "thing.1.glb" in one and one["thing.1.glb"] != one["thing.glb"]


FAILURES = {
    "NO_BUILD": "x = 1\n",
    "NOT_AN_ASSET": "def build(p):\n    return 'a box'\n",
    "PROGRAM_FAILED": "def build(p):\n    return 1 / 0\n",
    "PROGRAM_CRASHED": "import os\ndef build(p):\n    os._exit(3)\n",
    "PROGRAM_TIMEOUT": "import time\ndef build(p):\n    time.sleep(60)\n",
    "UNKNOWN_PARAM": "PARAMS = {'a': 1}\ndef build(p):\n    pass\n",
}


@pytest.mark.parametrize("code", FAILURES)
def test_each_way_a_program_fails_has_its_own_code(tmp_path, monkeypatch, code):
    monkeypatch.chdir(tmp_path)
    Path("bad.gw.py").write_text(FAILURES[code], encoding="utf-8")
    if code == "PROGRAM_TIMEOUT":
        monkeypatch.setattr(native, "TIMEOUT_S", 3)
    error = sdk("build", program="bad.gw.py", params={"b": 2} if code == "UNKNOWN_PARAM" else None)["error"]
    assert error["code"] == code and error["message"] and error["next"]
    assert not Path("out").exists(), "a failed build writes nothing"
