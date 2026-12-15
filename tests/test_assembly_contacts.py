"""Find loose parts during a clay study, including parts with no on= link."""
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import greenware
from helpers.three_ways import three_ways


ASSEMBLY = """from greenware import Asset, box, cylinder, drop

def build(p):
    a = Asset("assembly")
    a.part(box(.5, .5, .1), group="deck", material="wood")
    a.part(box(.1, .1, .1), group="load", material="mail", at=(0,0,.2))
    a.part(box(.1, .1, .1), group="raiser", material="wood", at=(0,0,.1))
    # Overlapping boxes around two circles, but a diagonal gap between the circles.
    for i in range(2):
        a.part(cylinder(.1,.1,sides=12), group="drum", material="steel", at=(1+.17*i,.17*i,0))
    a.levels(2, raiser=drop(1))
    return a
"""


@pytest.fixture
def bundle(workspace):
    return greenware.build(program="programs/assembly.gw.py", text=ASSEMBLY)


def test_contacts_group_unlinked_parts_by_actual_surfaces_on_every_route(bundle):
    got = three_ways("measure", bundle=bundle.bundle, contacts=True)
    assert got["bundle_generation"] == bundle.bundle_generation
    graph = got["contacts"]
    assert (graph["level"], graph["parts"], graph["component_count"]) == (0, 5, 3)
    assert [[m["id"] for m in c["members"]] for c in graph["components"]] == [[0,1,2], [3], [4]]
    assert [m["group"] for m in graph["components"][0]["members"]] == ["deck", "load", "raiser"]
    assert "contacts" not in greenware.measure(bundle.bundle).model_dump()
    far = greenware.measure(bundle.bundle, level=1, contacts=True, detail="full")
    assert far.contacts["component_count"] == 4 and far.contacts["parts"] == 4
    assert far.contacts["tolerance_m"] == pytest.approx(.00001)
    assert far.size == {"characters": len(far.model_dump_json()), "rows": 8}
    assert "4 separate sets" in far.text() and "3 drum" in far.text()
    assert "not shown" not in far.text()


def test_only_the_visible_damage_state_can_connect_two_parts(workspace):
    source = (Path(__file__).parent / "fixtures/orange_crate.gw.py").read_text(encoding="utf-8")
    asset = greenware.build(program="programs/orange_crate.gw.py", text=source)
    from greenware.bundle.read import read_bundle

    side = read_bundle(asset.bundle).sidecar
    visible, hidden = side["gameplay"]["damage"]
    contacts = greenware.measure(asset.bundle, contacts=True, detail="full").contacts
    seen = {m["id"] for row in contacts["components"] for m in row["members"]}
    assert set(visible["parts"]).issubset(seen)
    assert not seen.intersection(hidden["parts"])
    assert len(seen) == len(side["parts"]) - len(hidden["parts"])


def test_contacts_refuse_ambiguous_requests_and_point_inside_a_scene(bundle):
    for extra in ({"gap": ["0", "2"]}, {"gaps": ["0:1"]}, {"level": 2}, {"level": -1}):
        error = three_ways("measure", bundle=bundle.bundle, contacts=True, **extra)["error"]
        assert error["code"] == "BAD_ARGUMENT" and error["next"]
    scene = greenware.build(program="programs/place.scene.gw.py", text="""from greenware import Scene

def build(p):
    s = Scene("place")
    s.place(s.asset("assembly.gw.py"), key="installed")
    return s
""")
    with pytest.raises(greenware.GreenwareError) as caught:
        greenware.measure(scene.bundle, contacts=True)
    assert caught.value.code == "BAD_ARGUMENT" and "assets" in caught.value.next
    answer = three_ways("measure", bundle=scene.bundle, contacts=True)
    assert answer["error"]["code"] == caught.value.code and "assets" in answer["error"]["next"]


def test_contacts_include_a_small_rounding_tolerance_and_do_not_require_a_closed_surface():
    from greenware.measure.contacts import connected
    from greenware.measure.surface import Surface

    tri = np.array([[[0.,0.,0.], [1.,0.,0.], [0.,1.,0.]]])
    def plane(z):
        return Surface(tri+[0,0,z], np.zeros((1,3,2)))
    assert connected({3:plane(.00003), 1:plane(.000009), 5:plane(0)}) == [[1,5], [3]]


def test_every_contact_is_reported_while_the_answer_fits():
    from greenware.measure.contacts import contact_report

    identity = dict(asset="kit", source="a"*64, fingerprint="b"*64, bundle_generation="c"*64)
    parts = [SimpleNamespace(group="leg") for _ in range(33)]
    groups = [list(range(9)), *([i] for i in range(9, 33))]
    summary = contact_report(identity, parts, 0, groups, "summary")
    assert summary.contacts == contact_report(identity, parts, 0, groups, "full").contacts
    assert len(summary.contacts["components"]) == 25 and not summary.rest
    assert len(summary.contacts["components"][0]["members"]) == 9


def test_contacts_keep_exact_omissions_and_an_unbounded_full_result():
    from greenware.measure.contacts import contact_report

    identity = dict(asset="many", source="a"*64, fingerprint="b"*64, bundle_generation="c"*64)
    parts = [SimpleNamespace(group="tile") for _ in range(4000)]
    groups = [list(range(1500)), *([i] for i in range(1500, 4000))]
    summary = contact_report(identity, parts, 0, groups, "summary")
    graph = summary.contacts
    assert len(summary.model_dump_json()) <= 32_000 and "--detail full" in summary.rest
    assert graph["component_count"] == len(graph["components"])+graph["components_not_shown"] == len(groups)
    first = graph["components"][0]
    assert len(first["members"])+first["members_not_shown"] == 1500
    full = contact_report(identity, parts, 0, groups, "full")
    assert full.rows() == len(groups)+4000
    assert full.contacts["components"][-1]["members"] == [{"id":3999, "group":"tile"}]
