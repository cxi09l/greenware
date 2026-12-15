"""Capture a prepared asset script in a fresh local Roblox Studio viewport.

From the checkout, with the Greenware environment active, in PowerShell:

    greenware build --program tests/programs/plant.gw.py
    $preview = greenware roblox --bundle out/plant --json | ConvertFrom-Json
    python importers/greenware-roblox/capture.py --script $preview.script --picture out/plant.png

The helper uses Greenware's configured Studio. Pass --studio for a specific installation.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from greenware.errors import GreenwareError
from greenware.ops.roblox_studio import _read_receipt
from greenware.ops.roblox_studio_path import studio_path

SIZE = b"GREENWARE_RGBA_SIZE "
CHUNK = b"GREENWARE_RGBA_PART "


def read_image(log: Path) -> Image.Image:
    side, maximum = 0, 0
    encoded = bytearray()
    with log.open("rb") as lines:
        for line in lines:
            if line.startswith(SIZE):
                value = line[len(SIZE):].strip()
                if side or not value.isdigit() or len(value) > 4 or not 1 <= int(value) <= 1024:
                    raise ValueError("invalid or repeated Studio image size")
                side = int(value)
                maximum = 4 * ((side * side * 4 + 2) // 3)
            elif line.startswith(CHUNK):
                chunk = line[len(CHUNK):].rstrip(b"\r\n")
                if not 1 <= len(chunk) <= 1400 or len(encoded) + len(chunk) > maximum:
                    raise ValueError("unexpected or oversized Studio pixel data")
                encoded.extend(chunk)
    if not side or len(encoded) != maximum:
        raise ValueError("Studio returned an incomplete viewport capture")
    try:
        pixels = base64.b64decode(encoded, validate=True)
    except binascii.Error as error:
        raise ValueError("Studio returned malformed pixel data") from error
    if len(pixels) != side * side * 4:
        raise ValueError("Studio returned the wrong number of pixels")
    return Image.frombytes("RGBA", (side, side), pixels).convert("RGB")


def capture(script: Path, studio: Path, picture: Path) -> None:
    if not studio.is_file():
        raise ValueError(f"Studio executable is missing at {studio}")
    tail = Path(__file__).with_name("capture.luau")
    with tempfile.TemporaryDirectory(prefix="greenware-studio-picture-") as temp:
        scratch = Path(temp)
        probe, place, log = scratch / "capture.luau", scratch / "capture.rbxlx", scratch / "studio.log"
        probe.write_bytes(script.read_bytes() + b"\n" + tail.read_bytes())
        place.write_text('<roblox version="4"><Item class="Workspace" referent="RBX1">'
                         '<Properties/></Item></roblox>', encoding="utf-8")
        subprocess.run([str(studio.resolve()), "--task", "RunScript", "--localPlaceFile", str(place),
                        "--runScriptFile", str(probe), "--outputFile", str(log), "--quitAfterExecution"],
                       cwd=scratch.parent, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=True, timeout=120)
        # Studio echoes the script. Allow for line endings and the bounded 1024² RGBA payload.
        if log.is_file() and log.stat().st_size > 2 * probe.stat().st_size + 8 * 1024**2:
            raise ValueError("Studio returned an oversized capture log")
        _read_receipt(log)
        image = read_image(log)
    picture.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=picture.parent) as temp:
        staged = Path(temp) / "viewport.png"
        image.save(staged)
        staged.replace(picture)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", type=Path, required=True, help="trusted Luau script from greenware roblox")
    parser.add_argument("--picture", type=Path, required=True, help="local PNG destination")
    parser.add_argument("--studio", type=Path, help="RobloxStudioBeta.exe path")
    args = parser.parse_args()
    try:
        capture(args.script, args.studio or studio_path(), args.picture)
    except (GreenwareError, OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Studio viewport capture failed: {error}\n")
    print(f"Saved Studio viewport to {args.picture}")


if __name__ == "__main__":
    main()
