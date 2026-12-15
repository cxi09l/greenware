"""Sky, sun and mist are optional scene data. A comparison sheet always has its own light."""
import json
from pathlib import Path

import pytest

from greenware import Scene
from greenware.record.scene import ScenePlan
from helpers.three_ways import every_route


def test_direction_is_normalized_and_absent_world_has_no_settings():
    s = Scene("summit")
    s.place(s.asset("bench.gw.py"), key="seat")
    assert "environment" not in s.to_record(params={})
    s.environment(sky=(.5, .6, .8), sun=(-3, 0, 4), fog_distance=20)
    data = s.to_record(params={})
    checked = ScenePlan.model_validate(data)
    assert checked.environment.sun == pytest.approx([-.6, 0., .8])
    assert checked.environment.fog == checked.environment.sky
    with pytest.raises(ValueError, match="once"):
        s.environment()
    data["environment"]["sun"] = [0, 0, 0]
    with pytest.raises(ValueError, match="sun"):
        ScenePlan.model_validate(data)


@pytest.mark.parametrize("args", [
    dict(sky=[0, -.01, 1]), dict(sky=(.2, .9)), dict(sun=(0, 0, 0)), dict(sun=(0, float("nan"), 1)),
    dict(fog_distance=0), dict(fog_distance=True), dict(fog=[1, 1, 1]), dict(fog_distance=float("inf")),
    dict(sun_color=[1.001, .1, .1]), dict(sun_strength=-1), dict(sun_strength=True),
])
def test_atmosphere_checks_the_settings_before_adding_them(args):
    s = Scene("crest")
    with pytest.raises(ValueError):
        s.environment(**args)
    assert "environment" not in s.to_record(params={})


def test_authoring_round_trip_and_just_the_light_can_change(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("programs").mkdir()
    Path("programs/bench.gw.py").write_text("""from greenware import Asset, box
def build(p):
    b = Asset("bench")
    b.part(box(2., .5, .5), group="seat", material="oak")
    return b
""")
    entry = "programs/hill.scene.gw.py"
    Path(entry).write_text("""from greenware import Scene
PARAMS = {"haze": 40.}
def build(p):
    s = Scene("hill")
    s.place(s.asset("bench.gw.py"), at=(0,0,.25), key="chair")
    s.environment(sun=(0, -1, 1), sky=(.6, .85, 1.), fog=(.8, .7, .6), fog_distance=p.haze)
    return s
""")
    first = every_route("build", program=entry)
    assert "error" not in first, first
    base = Path(first["bundle"])
    layer = first["environment"]
    assert layer["fog_distance"] == 40. and layer["sky"] == [.6, .85, 1.]
    for file in ("hill.scene.json", "hill.scene.gw.json"):
        assert json.loads((base / file).read_bytes())["environment"] == layer
    assert every_route("measure", bundle=str(base))["environment"] == layer
    assert every_route("check", bundle=str(base))["ok"]
    revised = every_route("build", program=entry, params={"haze": 70})
    assert revised["environment"]["fog_distance"] == 70 and revised["fingerprint"] != first["fingerprint"]
    assert json.loads((base / "hill.scene.gw.json").read_bytes())["environment"] == revised["environment"]
