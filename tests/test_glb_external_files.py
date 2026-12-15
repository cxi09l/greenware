"""An otherwise valid box bundle must be self-contained, even with an accurate file inventory."""
import asyncio
import hashlib
import json
import sys

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

from greenware.bundle.read import parse_glb
from greenware.errors import GreenwareError
from helpers.three_ways import cli, sdk
from test_glb_bounds import GlbError, _glb, read_glb


@pytest.mark.parametrize("resource", ["buffers", "images"])
def test_external_file_is_identified_by_both_readers_and_every_check_route(workspace, resource, record_property):
    build = sdk("build", program="programs/box.gw.py")
    bundle = workspace / build["bundle"]
    glb = bundle / "box.glb"
    original = glb.read_bytes()
    doc, binary = parse_glb(original)
    assert read_glb(original).primitives()
    if resource == "buffers":
        doc["buffers"][0]["uri"] = "separate.bin"
    else:
        doc["images"] = [{"uri": "separate.png"}]
    external = _glb(doc, binary)
    with pytest.raises(GlbError, match="external URI") as importer_error:
        read_glb(external)
    with pytest.raises(GreenwareError, match="outside itself") as reader_error:
        parse_glb(external)
    glb.write_bytes(external)
    inventory_path = bundle / "box.files.json"
    inventory = json.loads(inventory_path.read_bytes())
    inventory["files"]["box.glb"] = hashlib.sha256(external).hexdigest()
    inventory_path.write_text(json.dumps(inventory), encoding="utf-8")

    args = {"bundle": build["bundle"]}
    sdk_result = sdk("check", **args)
    cli_result = cli("check", **args)

    async def stdio_check():
        transport = StdioTransport(command=sys.executable, args=["-m", "greenware", "mcp", "--workspace", str(workspace)])
        async with Client(transport) as client:
            result = await client.call_tool("check", args, raise_on_error=False)
            assert result.is_error
            return json.loads(result.content[0].text)

    mcp_result = asyncio.run(stdio_check())
    assert sdk_result == cli_result == mcp_result
    assert sdk_result["error"]["code"] == reader_error.value.code == "BAD_GLB"
    assert "outside itself" in sdk_result["error"]["message"]
    record_property("observation", json.dumps({
        "resource": resource,
        "original_glb_sha256": hashlib.sha256(original).hexdigest(),
        "changed_glb_sha256": inventory["files"]["box.glb"],
        "embedded_control": "both readers accepted",
        "importer_reader": str(importer_error.value),
        "sdk": sdk_result,
        "cli": cli_result,
        "stdio_mcp": mcp_result,
    }))
