"""Draw the same bundle through the SDK, CLI and stdio MCP on one designated adapter."""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from fastmcp import Client
from fastmcp.client.transports import StdioTransport

from greenware import sheet
from greenware.bundle.read import read_bundle
from compare_sheet_devices import DEVICES, picture_names, require_device


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


async def capture(bundle_path, label, destination, *, clay=False):
    bundle = read_bundle(bundle_path)
    expected_names = picture_names(clay)
    params = {"bundle": bundle_path.as_posix(), "device": "cpu" if label == "warp" else "gpu", "clay": clay}
    # StdioTransport starts with a minimal environment. Preserve graphics selection across the process boundary.
    keys = ("DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "WAYLAND_DISPLAY", "VK_DRIVER_FILES", "VK_ICD_FILENAMES",
            "__NV_PRIME_RENDER_OFFLOAD", "__GLX_VENDOR_LIBRARY_NAME", "__EGL_VENDOR_LIBRARY_FILENAMES",
            "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "USERPROFILE", "TEMP", "TMP")
    env = {k: os.environ[k] for k in keys if k in os.environ}
    transport = StdioTransport(command=sys.executable, args=["-m", "greenware", "mcp", "--workspace", str(Path.cwd())], env=env)
    async with Client(transport, timeout=180) as client:
        pictures = []
        tiles = []
        params_list = [params]
        for ask in params_list:
            report = sheet(**ask).model_dump(mode="json")
            require_device(label, report["device"])
            if report.get("clay", False) is not clay:
                raise ValueError("wrong surface mode")
            if report["bundle_generation"] != bundle.generation:
                raise ValueError("the bundle changed during capture")
            paths = [Path(p) for p in report["pictures"]]
            names = tuple(p.name for p in paths)
            if "wind" not in ask and names == expected_names[:-1]:
                # Since M1-08 a bundle without a wind behaviour needs an explicit strip request.
                params_list.append({**params, "wind": True})
            elif names != (("wind.png",) if "wind" in ask else expected_names):
                raise ValueError("incomplete SDK sheet set")
            raw = [p.read_bytes() for p in paths]
            command = [sys.executable, "-m", "greenware", "sheet", "--bundle", ask["bundle"],
                       "--device", ask["device"], "--json"]
            if ask.get("wind"):
                command.append("--wind")
            if clay:
                command.append("--clay")
            cli = json.loads(subprocess.check_output(command))
            if cli != report or [p.read_bytes() for p in paths] != raw:
                raise ValueError("CLI output differs from the SDK")
            # Agents use the public picture tool for both review requests.
            tool_args = {**params, "kind": "wind" if ask.get("wind") else "sheet"}
            result = await client.call_tool("picture", tool_args, raise_on_error=False)
            if (result.is_error or result.structured_content is not None or len(result.content) != 1 + len(raw)
                    or json.loads(result.content[0].text) != report):
                raise ValueError("MCP output differs from the SDK")
            for actual, expected in zip(result.content[1:], raw):
                if actual.type != "image" or actual.mime_type != "image/png" or base64.b64decode(actual.data) != expected:
                    raise ValueError("MCP image bytes differ from the SDK")
            pictures.extend(raw)
            tiles.extend(report["tiles"])
    bundle_files = [bundle.path / (bundle.asset + ".gw.json"), *sorted(bundle.path.glob("*.glb"))]
    record = {"asset": bundle.asset, "source": bundle.sidecar["source"], "fingerprint": bundle.sidecar["fingerprint"],
              "bundle_generation": bundle.generation, "bundle_files": {p.name: digest(p.read_bytes()) for p in bundle_files},
              "adapter": report["device"], "routes": ["sdk", "cli", "mcp"], "mcp_image_bytes_match": True,
              "clay": clay, "tiles": tiles,
              "pictures": {name: digest(raw) for name, raw in zip(expected_names, pictures, strict=True)}}
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as stage:
        completed = Path(stage) / "capture"
        completed.mkdir()
        for name, raw in zip(expected_names, pictures, strict=True):
            (completed / name).write_bytes(raw)
        (completed / "capture.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
        completed.rename(destination)
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("label", choices=DEVICES)
    parser.add_argument("out", type=Path, help="a new capture folder")
    parser.add_argument("--clay", action="store_true", help="compare the opaque gray shape without painted values")
    args = parser.parse_args()
    print(json.dumps(asyncio.run(capture(args.bundle, args.label, args.out, clay=args.clay))["adapter"]))
