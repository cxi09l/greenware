"""Freeze the comparison set before encoding. Compare each complete level with an ordinary game copy."""
import asyncio
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

import pytest

from engines.common import keep
from greenware.bundle.read import accessor, parse_glb, read_bundle
from greenware.bundle.write import write_bundle
from greenware.ops.build import build_bundle
from helpers.three_ways import sdk
from test_save import cli, tree
from test_scene_collection import courtyard


# Tiny, mechanical, rigged, painted, repeated geometry, a building with textures, and a mostly-image asset.
WEB_SET = ("box", "frame", "figure", "character", "mallotus", "uv_shelter", "tile")
TILE = """from greenware import Asset, box
import numpy as np

def build(p):
    a = Asset("tile")
    rng = np.random.default_rng(1929)
    stone = rng.integers(72, 174, (256, 256, 3), dtype=np.uint8)
    a.material("fleck", base_map=stone)
    a.part(box(.7, .7, .06), group="slab", material="fleck")
    return a
"""


def model(name):
    if name == "tile":
        Path("programs/tile.gw.py").write_text(TILE)
    _, _, data = build_bundle("programs/" + name + ".gw.py")
    path = Path("out") / name
    write_bundle(data, path)
    return path.as_posix()


def images(doc, binary):
    rows = []
    for image in doc.get("images", []):
        view = doc["bufferViews"][image["bufferView"]]
        start = view.get("byteOffset", 0)
        rows.append(binary[start:start + view["byteLength"]])
    return rows


def verify_pair(ordinary, game):
    from greenware.bundle.meshopt import unpack, EXT

    raw = ordinary.read_bytes()
    encoded = game.read_bytes()
    a, src = parse_glb(raw)
    compressed, stream = parse_glb(encoded)
    assert compressed["extensionsRequired"] == [EXT] and EXT in compressed["extensionsUsed"]
    b, dst = unpack(deepcopy(compressed), stream)
    assert len(a["accessors"]) == len(b["accessors"]) > 0
    for i in range(len(a["accessors"])):
        assert accessor(a, src, i).tobytes() == accessor(b, dst, i).tobytes()
    for field in ("nodes", "meshes", "skins", "animations", "accessors", "materials", "images"):
        assert a.get(field) == b.get(field)
    assert images(a, src) == images(b, dst)
    image_bytes = sum(map(len, images(a, src)))
    geometry = sum(a["bufferViews"][acc["bufferView"]]["byteLength"] for acc in a["accessors"])
    packed = sum(v.get("extensions", {}).get(EXT, v)["byteLength"] for v in compressed["bufferViews"]) - image_bytes
    return dict(file=game.name, full=len(raw), compressed=len(encoded), images=image_bytes,
                geometry=geometry, packed_geometry=packed, sha256=sha256(encoded).hexdigest())


@pytest.mark.parametrize("name", WEB_SET)
def test_meshopt_decodes_every_accessor_without_changing_the_author_or_the_default(workspace, name):
    source = model(name)
    before = tree(source)
    normal = sdk("export", bundle=source, out="normal", runtime=True)
    game = sdk("export", bundle=source, out="web", runtime=True, compress="meshopt")
    assert "error" not in game, game
    assert game["source"] == normal["source"] and game["fingerprint"] == normal["fingerprint"]
    assert game["output_id"] == normal["output_id"] and game["bundle_generation"] != normal["bundle_generation"]
    assert tree(source) == before
    ordinary = read_bundle("normal", runtime=True)
    result = read_bundle("web", runtime=True)
    assert result.sidecar == {**ordinary.sidecar, "compression": "meshopt"}
    records = [verify_pair(Path("normal") / level["file"], Path("web") / level["file"])
               for level in ordinary.sidecar["levels"]]
    inventory = json.loads(Path("web", name + ".files.json").read_bytes())
    assert all(inventory["files"][row["file"]] == row["sha256"] for row in records)
    assert result.generation == game["bundle_generation"]
    assert game["glb_bytes"] == {key: sum(r[old] for r in records)
                                 for key, old in (("ordinary", "full"), ("compressed", "compressed"), ("images", "images"))}
    assert "glb_bytes" not in normal
    keep("M1-50/bytes", {name + ".json": records})
    print("MESHOPT", name, json.dumps(records))


def test_no_silent_fallback_or_partial_copy(workspace, monkeypatch):
    source = model("box")
    for opts in ({"compress": "meshopt"}, {"runtime": True, "compress": "whatever"}):
        assert sdk("export", bundle=source, out="web", **opts)["error"]["code"] == "BAD_ARGUMENT"
    monkeypatch.setenv("GREENWARE_MESHOPT_ARCHIVE", "missing.tgz")
    err = sdk("export", bundle=source, out="web", runtime=True, compress="meshopt")["error"]
    assert err["code"] == "MISSING_PACKAGE" and "compress" in err["next"]
    assert not Path("web").exists()
    assert "error" not in sdk("export", bundle=source, out="standard", runtime=True)


def test_meshopt_is_the_same_option_over_sdk_cli_and_collection_mcp(workspace):
    from fastmcp import Client
    from greenware.ops.mcp import server

    args = dict(bundle=model("character"), runtime=True, compress="meshopt")

    async def send():
        async with Client(server(collection=True)) as client:
            answer = await client.call_tool("export", {**args, "out": "mcp"})
            return json.loads(answer.content[0].text)

    a = sdk("export", out="sdk", **args)
    assert "error" not in a, a
    assert cli("export", out="cli", **args) == {**a, "bundle": "cli"}
    assert asyncio.run(send()) == {**a, "bundle": "mcp"}
    assert tree("cli") == tree("sdk") == tree("mcp")
    refused = sdk("matrix", bundle="sdk", engines=["godot"])
    assert refused["error"]["code"] == "BAD_ARGUMENT" and "compress" in refused["error"]["next"]


def test_invalid_counts_and_ranges_are_rejected_before_decode(workspace, monkeypatch):
    from greenware.bundle import meshopt
    from greenware.errors import GreenwareError

    source = model("frame")
    assert "error" not in sdk("export", bundle=source, out="web", runtime=True, compress="meshopt")
    data = Path("web/frame.glb").read_bytes()
    monkeypatch.setattr(meshopt, "_codec", lambda *a: pytest.fail("attempted decode"))
    for key, value in [("count", 2 ** 42), ("byteStride", 0), ("byteOffset", -1),
                       ("mode", "UNKNOWN"), ("buffer", 1), ("byteLength", 2 ** 40)]:
        doc, binary = parse_glb(data)
        ext = next(v["extensions"][meshopt.EXT] for v in doc["bufferViews"] if "extensions" in v)
        ext[key] = value
        with pytest.raises(GreenwareError, match="BAD_BUNDLE"):
            meshopt.unpack(doc, binary)


def test_missing_decoder_on_a_web_scene_reports_the_missing_package(courtyard, monkeypatch):
    game = sdk("export", bundle=courtyard["bundle"], out="web", runtime=True, compress="meshopt")
    assert "error" not in game, game
    monkeypatch.setenv("GREENWARE_MESHOPT_ARCHIVE", "missing.tgz")
    error = sdk("matrix", bundle="web", engines=["three"])["error"]
    assert error["code"] == "MISSING_PACKAGE" and "compress" in error["next"]


def test_compressed_bytes_only_load_and_update_from_the_game_store(workspace):
    import subprocess
    from conftest import ROOT

    versions = []
    for leaves in (8, 12):
        _, _, built = build_bundle("programs/potted.gw.py", {"leaves": leaves})
        write_bundle(built, Path("out/potted"))
        dest = Path(f"v{leaves}")
        result = sdk("export", bundle="out/potted", out=str(dest), runtime=True, compress="meshopt")
        assert "error" not in result, result
        versions.append(str(dest.resolve()))
    check = subprocess.run(["node", str(ROOT / "tests/engines/three_bytes.mjs"), *versions],
                           capture_output=True, text=True, timeout=90)
    assert check.returncode == 0, check.stderr
    report = json.loads(check.stdout.strip().splitlines()[-1])
    assert report["levels"] >= 2 and report["requests"] == 0 and report["restored"] == 1
