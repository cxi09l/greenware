"""Check compact responses using real SDK, CLI and MCP serialization."""
from pathlib import Path

import greenware as gw
from helpers.three_ways import every_route


def test_concise_responses_are_identical(workspace):
    contract = every_route("discover", ids=["api:material", "kind:loft"], brief=True)
    assert contract["counts"]["entries"] == 2
    source = workspace / "programs" / "box.gw.py"
    source.write_bytes((Path(__file__).parent / "programs/box.gw.py").read_bytes())
    result = gw.build(program="programs/box.gw.py")
    answer = every_route("measure", bundle=result.bundle, brief=True)
    assert answer["facts"]["bundle_generation"] == result.bundle_generation
    assert answer["samples"]["levels"][0]["triangles"] > 0
