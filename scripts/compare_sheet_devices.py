"""Compare decoded review sheets on the four milestone devices and retain visible differences."""
from __future__ import annotations

import argparse
import hashlib
from itertools import combinations
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from greenware.view.sheets import PICTURES, sheet_layout


# The names come from adapter.info. A second route to one device cannot fill a missing slot.
DEVICES = {
    "rtx3070": (r"NVIDIA GeForce RTX 3070", "DiscreteGPU", {"D3D12", "Vulkan"}),
    "warp": (r"Microsoft Basic Render Driver", "CPU", {"D3D12"}),
    "vega10": (r"AMD Radeon Vega 10 Graphics(?: \(RADV RAVEN\))?", "IntegratedGPU", {"Vulkan"}),
    "gtx1660ti": (r"NVIDIA GeForce GTX 1660 Ti(?: with Max-Q Design)?", "DiscreteGPU", {"Vulkan"}),
}
TILE_KINDS = {"sheet.png": {"side", "distance", "scale", "pose"}, "values.png": {"value"}, "wind.png": {"wind"}}
DIFFERENCE_GAIN = 32


def require_device(label, observed):
    name, kind, backends = DEVICES[label]
    if (not re.fullmatch(name, observed["name"], re.IGNORECASE)
            or observed["type"] != kind or observed["backend"] not in backends):
        raise ValueError(f"{label}: unexpected adapter {observed}")


def mean_percent(delta):
    # Sum before division so a difference exactly at 1% or 4% stays on the boundary.
    return 100 * int(delta.sum()) / (255 * delta.size)


def compare_images(first, second, rectangles):
    """Mean absolute sRGB channel difference as a percentage of the full 8-bit range."""
    if first.size != second.size:
        raise ValueError(f"image dimensions differ: {first.size} vs {second.size}")
    if first.mode != "RGB" or second.mode != "RGB":
        raise ValueError("expected RGB review pictures")
    a = np.asarray(first, dtype=np.int16)
    b = np.asarray(second, dtype=np.int16)
    delta = np.abs(a - b)
    tiles = []
    for x, y, right, bottom in rectangles:
        if not (0 <= x < right <= first.width and 0 <= y < bottom <= first.height):
            raise ValueError(f"tile rectangle outside image: {(x, y, right, bottom)}")
        for frame in (a, b):
            crop = frame[y:bottom, x:right]
            if np.all(crop == crop[0, 0]):
                raise ValueError(f"blank render tile at {(x, y)}")
        tiles.append(mean_percent(delta[y:bottom, x:right]))
    if not tiles:
        raise ValueError("no rendered tiles to compare")
    mean = mean_percent(delta)
    metrics = {"mean_percent": mean, "tiles_percent": tiles, "max_channel_delta": int(delta.max()),
               "passed": mean < 1 and max(tiles) < 4}
    diff = Image.fromarray(np.minimum(delta * DIFFERENCE_GAIN, 255).astype(np.uint8))
    return metrics, diff


def picture_names(clay):
    return ("sheet.png", "wind.png") if clay else PICTURES


def layout(name, tiles):
    """Match the review sheet, including both full-width rows for a moving figure."""
    if not tiles:
        raise ValueError(f"{name}: no tiles")
    if name == "sheet.png":
        poses = [t for t in tiles if t["kind"] == "pose" or "pose" in t]
        if poses:
            levels = len(poses) // 2
            wanted = [(kind, pose, k) for kind, pose in (("side", "rest"), ("pose", "test"))
                      for k in range(levels)]
            if (levels < 2 or poses != tiles[-len(poses):]
                    or [(t["kind"], t.get("pose"), t.get("level")) for t in poses] != wanted):
                raise ValueError("expected matched rest and pose rows ordered by level")
            return sheet_layout(len(tiles), levels, len(poses))
    close = sum(1 for tile in tiles if tile["kind"] == "side" and tile.get("level"))
    return sheet_layout(len(tiles), 4 if name == "wind.png" else 3, close)


def load_capture(root, device, *, clay=False):
    folder = root / device
    record = json.loads((folder / "capture.json").read_bytes())
    require_device(device, record["adapter"])
    if set(record["routes"]) != {"sdk", "cli", "mcp"} or not record["mcp_image_bytes_match"]:
        raise ValueError(f"{device}: missing interface evidence")
    if record.get("clay", False) is not clay:
        raise ValueError(f"{device}: different clay setting")
    if set(record["pictures"]) != set(picture_names(clay)):
        raise ValueError(f"{device}: incomplete set of review sheets")
    if clay and any(t["kind"] == "value" for t in record["tiles"]):
        raise ValueError(f"{device}: clay cannot include value tiles")
    frames = {}
    for name, digest in record["pictures"].items():
        path = folder / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"{device}/{name}: capture digest mismatch")
        with Image.open(path, formats=["PNG"]) as image:
            frames[name] = image.copy()
    return record, frames


def qualify(captures, out, *, clay=False):
    out.mkdir(parents=True, exist_ok=True)
    loaded = {label: load_capture(captures, label, clay=clay) for label in DEVICES}
    reference = loaded["rtx3070"][0]
    for label, (record, _) in loaded.items():
        for field in ("asset", "source", "fingerprint", "bundle_generation", "bundle_files", "tiles"):
            if record[field] != reference[field]:
                raise ValueError(f"{label}: different {field}")
    order = {name: [] for name in picture_names(clay)}
    for tile in reference["tiles"]:
        matches = [name for name in order if tile["kind"] in TILE_KINDS[name]]
        if len(matches) != 1:
            raise ValueError(f"unassigned tile or ambiguous sheet for {tile['kind']!r}")
        order[matches[0]].append(tile)
    pairs = {}
    pictures = {}
    for left, right in combinations(DEVICES, 2):
        pair = f"{left}--{right}"
        pairs[pair] = {}
        for name, tiles in order.items():
            dimensions, boxes = layout(name, tiles)
            a, b = loaded[left][1][name], loaded[right][1][name]
            if a.size != dimensions or b.size != dimensions:
                raise ValueError(f"{pair}/{name}: dimensions disagree with tile layout")
            metrics, diff = compare_images(a, b, boxes)
            filename = f"{pair}-{name}"
            pictures[filename] = diff
            pairs[pair][name] = {**metrics, "difference": filename}
    report = {"asset": reference["asset"], "fingerprint": reference["fingerprint"], "clay": clay,
              "device_names": {label: record["adapter"] for label, (record, _) in loaded.items()},
              "whole_sheet_limit_percent": 1, "tile_limit_percent": 4, "difference_gain": DIFFERENCE_GAIN,
              "tile_order": order,
              "pairs": pairs, "passed": all(item["passed"] for pair in pairs.values() for item in pair.values())}
    with TemporaryDirectory(dir=out) as temp:
        stage = Path(temp)
        for pair in pairs.values():
            for entry in pair.values():
                path = stage / entry["difference"]
                pictures[path.name].save(path)
                entry["difference_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        receipt = stage / "comparison.json"
        receipt.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
        for name in pictures:
            (stage / name).replace(out / name)
        receipt.replace(out / receipt.name)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--clay", action="store_true", help="require gray shape captures on every device")
    args = parser.parse_args()
    raise SystemExit(0 if qualify(args.captures, args.out, clay=args.clay)["passed"] else 1)
