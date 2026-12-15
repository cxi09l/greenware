"""Redraw from data alone, including when the author files cannot be opened."""
import hashlib
import json
from pathlib import Path

import pytest

from greenware.bundle.read import read_bundle
from greenware.record import received
from helpers.three_ways import sdk
from test_save import cli, tree


def received_copy(name="box", merge="material"):
    original = sdk("build", program=f"programs/{name}.gw.py", merge=merge)
    assert "error" not in original, original
    folder = Path(original["bundle"])
    for item in folder.iterdir():
        if item.is_file() and not item.name.endswith((".gw.json", ".files.json", ".history.json",
                                                      ".parts.json", ".parts.bin")):
            item.unlink()
    (folder / (name + ".gw.py")).mkdir()  # opening the program as a file fails on every platform
    (folder / "shadow.py").write_text("raise RuntimeError('do not import')\n")
    return original, folder


@pytest.mark.parametrize("name,merge", [("box", "material"), ("bracket", "group"), ("character", "material")])
def test_review_draws_real_geometry_and_never_opens_the_program_or_uses_supplied_images(workspace, name, merge):
    original, folder = received_copy(name, merge)
    before = tree(folder)
    answer = sdk("first_look", bundle=str(folder), out="preview")
    assert "error" not in answer, answer
    assert answer["fingerprint"] == original["fingerprint"] and answer["output_id"] == original["output_id"]
    assert answer["triangles"] == [level["triangles"] for level in original["levels"]]
    assert answer["pictures"] and all(Path(p).read_bytes().startswith(b"\x89PNG") for p in answer["pictures"])
    assert answer["program_run"] is False and tree(folder) == before
    assert not list(Path("preview").rglob("*.py")) and not list(Path("preview").glob("*.parts.*"))
    assert read_bundle("preview", runtime=True).generation == answer["bundle_generation"]
    assert sdk("first_look", bundle=str(folder), out="preview")["error"]["code"] == "DESTINATION_EXISTS"


def replace_record(folder, doc):
    file = folder / "box.parts.json"
    file.write_text(json.dumps(doc))
    inventory = folder / "box.files.json"
    meta = json.loads(inventory.read_bytes())
    meta["files"][file.name] = hashlib.sha256(file.read_bytes()).hexdigest()
    inventory.write_text(json.dumps(meta))


def test_received_record_without_a_matching_fingerprint_never_becomes_game_data(workspace):
    _, folder = received_copy()
    doc = json.loads((folder / "box.parts.json").read_bytes())
    doc["parts"][0]["shape"]["params"]["size"][0] += .23
    replace_record(folder, doc)
    answer = sdk("first_look", bundle=str(folder), out="preview")
    assert answer["error"]["code"] == "BAD_BUNDLE"
    assert "Ask the author" in answer["error"]["next"] and "first_look" in answer["error"]["next"]
    assert not Path("preview").exists()


def test_named_data_and_default_blades_are_counted_before_drawing(workspace):
    from greenware.errors import GreenwareError
    from greenware.record.schema import ShapeRecord
    from greenware.draw.growing import draw_ribbon

    shape = ShapeRecord(kind="ribbon", params={"width": .03, "length": .3})
    assert received._estimate(shape) >= draw_ribbon(shape.params).triangles
    _, folder = received_copy()
    doc = json.loads((folder / "box.parts.json").read_bytes())
    doc["parts"][0]["values"] = {f"custom{i}": .4 for i in range(6)}
    replace_record(folder, doc)
    with pytest.raises(GreenwareError, match="TOO_MANY_VALUES"):
        received.load(folder)


def test_an_over_limit_record_is_refused_before_draw_or_publication(workspace, monkeypatch):
    from greenware.errors import GreenwareError

    _, folder = received_copy()
    doc = json.loads((folder / "box.parts.json").read_bytes())
    doc["parts"][0]["shape"] = {"kind": "sphere", "params": {"radii": [1, 1, 1], "segments": 990, "rings": 490}}
    doc["parts"] = [{**doc["parts"][0], "id": i} for i in range(4)]
    replace_record(folder, doc)
    with pytest.raises(GreenwareError, match="input triangles"):
        received.load(folder)
    answer = sdk("first_look", bundle=str(folder), out="preview")
    assert answer["error"]["code"] == "BAD_RECORD" and "input triangles" in answer["error"]["message"]
    assert not Path("preview").exists()
    monkeypatch.setattr(received, "RECORD_BYTES", 12)
    with pytest.raises(GreenwareError, match="12 bytes"):
        received.load(folder)


@pytest.mark.parametrize("fault", ["missing", "directory", "oversize"])
def test_a_lost_ledger_is_a_bundle_fault_and_an_oversized_one_is_a_record_limit(tmp_path, fault, monkeypatch):
    from greenware.bundle import history
    from greenware.errors import GreenwareError

    ledger = tmp_path / "seat.history.json"
    inventory = tmp_path / "seat.files.json"
    inventory.write_text(json.dumps({"history": "a" * 64}))
    side = {"asset": "seat", "files": inventory.name}
    if fault == "directory":
        ledger.mkdir()
    if fault == "oversize":
        ledger.write_bytes(b"x" * 129)
        monkeypatch.setattr(received, "RECORD_BYTES", 128)
    with pytest.raises(GreenwareError) as error:
        history.read(tmp_path, side, {}, budget=received.Inputs())
    assert error.value.code == ("BAD_RECORD" if fault == "oversize" else "BAD_BUNDLE")
    assert "history" in error.value.message
    if fault == "oversize":
        assert "128" in error.value.message


def test_first_look_names_the_missing_inventory_before_drawing(tmp_path):
    from greenware.errors import GreenwareError

    (tmp_path / "bench.gw.json").write_bytes(b"{}")
    with pytest.raises(GreenwareError) as error:
        received.load(tmp_path)
    assert error.value.code == "BAD_BUNDLE"
    assert "bench.files.json" in error.value.message


def test_all_routes_review_the_same_asset_from_data(workspace):
    import asyncio
    from fastmcp import Client
    from greenware.ops.mcp import server

    original, folder = received_copy()

    async def request():
        async with Client(server(collection=True)) as client:
            result = await client.call_tool("first_look", {"bundle": folder.as_posix(), "out": "client"})
            assert any(getattr(c, "type", "") == "image" for c in result.content)
            return json.loads(result.content[0].text)

    for result in (cli("first_look", bundle=folder.as_posix(), out="shell"), asyncio.run(request()),
                   sdk("first_look", bundle=folder.as_posix(), out="sdk")):
        assert "error" not in result, result
        assert result["fingerprint"] == original["fingerprint"]
        assert result["program_run"] is False
    assert tree("shell") == tree("client") == tree("sdk")


def test_received_clay_needs_no_program_and_does_not_repaint_the_game_files(workspace):
    import asyncio
    from fastmcp import Client
    from PIL import Image
    from greenware.ops.mcp import server

    original, folder = received_copy("bracket", "group")
    before = tree(folder)
    finished = sdk("first_look", bundle=str(folder), out="paint")
    assert "clay" not in finished and finished["program_run"] is False
    args = {"bundle": folder.as_posix(), "clay": True}

    async def request():
        async with Client(server(collection=True)) as client:
            result = await client.call_tool("first_look", {**args, "out": "client"})
            assert any(getattr(c, "type", "") == "image" for c in result.content)
            return json.loads(result.content[0].text)

    for answer in (cli("first_look", **args, out="shell"), asyncio.run(request()),
                   sdk("first_look", **args, out="sdk")):
        assert "error" not in answer, answer
        assert answer["program_run"] is False and answer["clay"] is True
        assert answer["fingerprint"] == original["fingerprint"]
        assert answer["bundle_generation"] == finished["bundle_generation"]
        sheet, = map(Path, answer["pictures"])
        with Image.open(sheet) as pic:
            assert pic.info["Greenware"].endswith("/clay")
        assert sheet.read_bytes() != Path(finished["pictures"][0]).read_bytes()
        assert not (sheet.parent / "values.png").exists()
        assert not list(sheet.parent.glob("*.gw.py"))
        for file in Path("paint").iterdir():
            if file.suffix != ".png":
                assert file.read_bytes() == (sheet.parent / file.name).read_bytes()
    assert tree(folder) == before
    assert tree("sdk") == tree("client") == tree("shell")
