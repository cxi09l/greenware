"""MS-05. A reproducible scene may still disagree about the kit it uses."""
from pathlib import Path
import shutil

import pytest

from conftest import ROOT, validate_glbs
from greenware.bundle.read import parse_glb
from helpers import three_ways as tw

MODULE = '''from greenware import Asset, box

PARAMS = {"module": 1., "pivot_rule": "ground", "palette": "copper",
          "attachment_names": ["east", "west"], "high": False, "wrong": False, "finish": .62}


def build(p):
    a = Asset("NAME")
    a.material("trim", base_color="#A46041", roughness=p.finish)
    a.palette({"trim": {"color": "#A46041", "roughness": p.finish, "metallic": 0.}})
    panel = a.part(box(p.module, .13, 2.), group="panel", material="trim", at=(0,0,1.5 if p.high else 1.))
    a.attach("East" if p.wrong else "east", on=panel, at=(p.module/2,0,0))
    a.attach("west", on=panel, at=(-p.module/2,0,0))
    return a
'''
STREET = '''from greenware import Scene

def build(p):
    s = Scene("block")
    s.shared(module=1., palette="copper", pivot_rule="ground")
    s.place(s.asset("shop.gw.py"))
    s.place(s.asset("cafe.gw.py"), at=(1,0,0), params=OVERRIDE)
    return s
'''


def place(params, *, body=MODULE, street=STREET):
    for name in ["shop", "cafe"]:
        Path(f"{name}.gw.py").write_text(body.replace("NAME", name), encoding="utf8")
    source = "block.scene.gw.py"
    Path(source).write_text(street.replace("OVERRIDE", repr(params)), encoding="utf8")
    result = tw.sdk("build", program=source)
    assert "bundle" in result, result
    return result["bundle"]


@pytest.mark.parametrize("params,words", [
    ({"module": .75}, ["module", "0.75", "1"]),
    ({"palette": "lime"}, ["palette", "lime", "copper"]),
    ({"pivot_rule": "centre"}, ["pivot_rule", "ground", "centre"]),
    ({"wrong": True}, ["attachment", "East", "east"]),
    ({"high": True}, ["ground", "0.5"]),
    ({"finish": .4}, ["palette", "trim", "roughness", "0.4", "0.62"]),
])
def test_coherence_is_a_check_of_what_built_and_names_both_values(workspace, params, words):
    bundle = place(params)
    folder = Path(bundle)
    files = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    result = tw.three_ways("check", bundle=bundle)
    assert result["integrity"] == "match" and not result["ok"], result
    assert result["recorded"] == result["rebuilt"] == result["files"]
    assert all(a["ok"] for a in result["assets"])
    issue = str(result["coherence"])
    assert "cafe" in issue and all(w in issue for w in words), issue
    assert files == {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_the_cli_shows_the_fix_and_a_rebuilt_consistent_scene_passes(workspace, capsys):
    from greenware.ops import cli

    bundle = place({"module": .5})
    assert cli.main(["check", "--bundle", bundle]) == 2
    message = capsys.readouterr().out
    assert "cafe" in message and "0.5" in message and "scene.shared" in message
    corrected = place({"module": 1, "attachment_names": ["west", "east"]})
    assert tw.three_ways("check", bundle=corrected)["ok"]


def test_same_asset_variants_keep_their_socket_names_without_a_list(workspace):
    body = MODULE.replace('"attachment_names": ["east", "west"], ', '')
    street = STREET.replace("cafe.gw.py", "shop.gw.py")
    bundle = place({"wrong": True}, body=body, street=street)
    answer = tw.sdk("check", bundle=bundle)
    assert not answer["ok"] and "shop.2" in str(answer["coherence"])


def test_the_difference_after_a_dozen_matching_attachments_is_named(workspace):
    body = MODULE.replace('"attachment_names": ["east", "west"], ', '')
    body = body.replace('    return a', '''    for i in range(12):
        a.attach(f"socket_{i:02}", on=panel)
    a.attach("z_left" if p.high else "z_right", on=panel)
    return a''').replace('1.5 if p.high else 1.', '1.')
    folder = place({"high": True}, body=body, street=STREET.replace("cafe.gw.py", "shop.gw.py"))
    checked = tw.sdk("check", bundle=folder)
    assert not checked["ok"]
    line, = checked["coherence"]
    assert "z_left" in line and "z_right" in line and "shop.2" in line


def test_unrelated_objects_can_have_different_attachments(workspace):
    body = MODULE.replace('"attachment_names": ["east", "west"], ', '').replace('a.attach("west"', 'a.attach("NAME"')
    bundle = place({}, body=body)
    assert tw.sdk("check", bundle=bundle)["ok"]


@pytest.mark.parametrize("swap", [False, True])
def test_an_identical_family_texture_is_stored_once_but_a_local_repaint_is_independent(workspace, swap):
    shutil.copytree(ROOT / "tests" / "fixtures" / "atlas", "kit")
    scene = Path("kit/strip.scene.gw.py")
    scene.write_text('''from greenware import Scene

def build(p):
    s = Scene("strip")
    s.place(s.asset("arcade.gw.py"))
    s.place(s.asset("kiosk.gw.py"), at=(3,0,0), params={"swap": SWAP})
    return s
'''.replace("SWAP", str(swap)), encoding="utf8")
    built = tw.sdk("build", program=scene.as_posix())
    assert "bundle" in built, built
    folder = Path(built["bundle"])
    path = folder / "strip.scene.glb"
    doc, data = parse_glb(path.read_bytes())
    assert len(doc["meshes"]) == 2
    for key in ("materials", "textures", "images"):
        assert len(doc[key]) == (2 if swap else 1), key
    assert len(doc["samplers"]) == 1
    assert [m["primitives"][0]["material"] for m in doc["meshes"]] == [0, int(swap)]
    assert data.count(b"\x89PNG\r\n\x1a\n") == (2 if swap else 1)
    report, = validate_glbs([path.resolve()])
    assert report["errors"] == report["warnings"] == 0, report
    assert tw.sdk("check", bundle=built["bundle"])["ok"]
