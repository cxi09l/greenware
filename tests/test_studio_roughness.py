"""Only a verified, unpainted native surface can explain a loss of chroma."""
from types import SimpleNamespace

from greenware.ops.roblox_native import _plastic_slots, _matches_plastic


def test_select_only_unmapped_plain_matte_slots():
    pbr = dict(roughnessFactor=.86, metallicFactor=0.)
    material = dict(name="wood", pbrMetallicRoughness=pbr)
    bundle = SimpleNamespace(sidecar={"parts": [{"group": "roof", "material": "wood"}]},
                             levels=[({"materials": [material]}, [])])
    observed = dict(surface="SmoothPlastic", paint_count=0, opacity=1.)
    receipt = {"levels": [{"parts": [observed]}]}
    plan = {"levels": [{"primitives": [dict(material="wood")]}]}
    assert _plastic_slots(bundle, plan, receipt, "roof") == {"wood"}
    white = [1., 1., 1., 1.]
    painted = {"levels": [{"primitives": [dict(material="wood", colors=[white])]}]}
    measured = dict(observed, paint_count=1, neutral_paint=True)
    def slots(row):
        return _plastic_slots(bundle, painted, {"levels": [{"parts": [row]}]}, "roof")
    assert slots(measured) == {"wood"}
    assert not slots(dict(measured, neutral_paint=False))
    assert not slots(dict(observed, paint_count=1))
    white[0] = .9
    assert not slots(measured)
    for patch in (dict(surface="Neon"), dict(paint_count=3), dict(opacity=.5),
                  dict(base_map="texture"), dict(project="other")):
        receipt["levels"][0]["parts"] = [dict(observed, **patch)]
        assert not _plastic_slots(bundle, plan, receipt, "roof")
    receipt["levels"][0]["parts"] = [observed]
    for patch in (dict(roughnessFactor=.5), dict(metallicFactor=1), dict(baseColorTexture={"index": 0})):
        material["pbrMetallicRoughness"] = dict(pbr, **patch)
        assert not _plastic_slots(bundle, plan, receipt, "roof")


def test_lost_chroma_requires_close_independent_agreement():
    actual = dict(engine=[88., 84., 85.], sample_pixels=2500, hue_off=32., compared=True)
    matched = dict(actual, sheet=[88., 85., 85.], raw_off=1., hue_off=None)
    assert _matches_plastic(actual, matched)
    assert not _matches_plastic(actual, dict(matched, raw_off=10.))
    assert not _matches_plastic(actual, dict(matched, sheet=[80., 60., 50.]))
    assert not _matches_plastic(actual, dict(matched, sample_pixels=7))
    assert not _matches_plastic(dict(actual, engine=[255., 0., 0.]), matched)
