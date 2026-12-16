from greenware.ops.brief import measurements


def test_scene_sample_keeps_source_and_node_ids_with_upstream_omissions():
    result = measurements({
        "scene": "plaza", "assets": [{"asset": "lamp", "source": "f"*64, "placed": 12, "min": [0]*3}],
        "placements": [{"name": f"lamp_{i}", "node": i, "mesh_node": i+20, "asset": "lamp",
                        "at": [0, i, 0], "min": [0]*3, "max": [1]*3} for i in range(10)],
        "placements_not_shown": 2,
    })
    assert result.counts["placements"] == 12
    assert result.omitted["placements"] == 12 - len(result.samples["placements"])
    assert result.samples["assets"] == [{"asset": "lamp", "source": "f"*64, "placed": 12}]
    assert result.samples["placements"][0] == {"name": "lamp_0", "node": 0, "mesh_node": 20,
                                                "asset": "lamp", "at": [0, 0, 0]}
