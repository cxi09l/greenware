"""Preserve an instance choice when the undamaged panel changes dimensions."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from engines.common import ROOT, keep
from greenware import GreenwareError, build, update
from greenware.matrix.engines import engine_path
from greenware.matrix.run import UPROJECT

pytestmark = [pytest.mark.engine, pytest.mark.unreal]


def test_game_damage_choice_survives_a_good_edit_and_a_bad_edit_is_refused(workspace):
    program = Path(shutil.copy(ROOT / "tests/fixtures/switch_case.gw.py", workspace))
    before, invalid, revised = [
        str(Path(build(str(program), params=options, out=where).bundle).resolve())
        for where, options in (("A", {}), ("B", {"rename": True}), ("C", {"width": .94}))]
    project = workspace / "game/Damage.uproject"
    (project.parent / "Content").mkdir(parents=True)
    project.write_text(json.dumps(UPROJECT), encoding="utf8")
    place = dict(engine="unreal", map_path="/Game/Game/Corner", placement="Bakery sign", scene=str(project))

    def inspect(path, phase):
        output = workspace / f"{phase}.json"
        script = Path(__file__).with_name("unreal_damage_revisions.py").resolve()
        request = dict(first=before, renamed=invalid, phase=phase, map=place["map_path"],
                       placement=place["placement"], output=str(output))
        cmd = [str(engine_path("unreal")), str(path), f"-ExecutePythonScript={script}",
               "-RenderOffScreen", "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout"]
        run = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=900,
                             env={**os.environ, "GREENWARE_DAMAGE_MAP": json.dumps(request)})
        assert not run.returncode and output.is_file(), run.stdout[-2000:]
        state = json.loads(output.read_bytes())
        assert "error" not in state, state
        return state

    def inventory():
        return {f.relative_to(project.parent): sha256(f.read_bytes()).hexdigest()
                for f in (project.parent / "Content").rglob("*") if f.is_file()}

    initial = inspect(project, "place")
    hashes = inventory()
    with pytest.raises(GreenwareError) as denied:
        update(bundle=invalid, out="rejected", **place)
    assert "damage" in denied.value.message and not Path("rejected").exists()
    assert inventory() == hashes
    receipt = update(bundle=revised, out="revised", **place)
    assert receipt.reopened and receipt.changes["damage"] == "broken"
    final = inspect(Path(receipt.scene).resolve(), "open")
    assert inventory() == hashes
    keep("M2-13/unreal-revisions", {"first.json": initial, "last.json": final,
                                   "bad.json": {"refusal": denied.value.message}})
    direct = initial.pop("direct")
    assert "conflicts" in direct["Name"] and "ProjectLabel" in direct["Below"]
    assert initial["active"] == initial["game"] == ["broken"] and initial["project"] == ["PriceCard"]
    assert initial.pop("width_cm") == pytest.approx(60.)
    assert final.pop("width_cm") == pytest.approx(94.)
    assert initial == final
