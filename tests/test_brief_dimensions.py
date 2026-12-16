from greenware.ops.brief import measurements


def test_asset_bounds_and_scene_bounds_are_preserved_in_metres():
    bounds = {"min": [0, 0, 0], "max": [0.04, 1.25, 3]}
    asset = measurements({"asset": "panel", "levels": [{"level": 0, "bounds_m": bounds}]})
    scene = measurements({"scene": "wall", "bounds": bounds})
    assert asset.samples["levels"][0]["bounds_m"] == bounds
    assert scene.facts["bounds"] == bounds
    assert asset.facts["units"] == scene.facts["units"] == "m"
