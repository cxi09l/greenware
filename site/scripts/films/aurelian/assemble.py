"""Verify the lossless Aurelian plates, compare an alternate pass and make a silent master."""
import argparse
import json
import subprocess

from PIL import Image

from common import COUNT, RATE, digest, encode_settings, read_track, take_path, verify_clip


def audit(directory, first, stop, match):
    recipe = json.loads((directory / "sources.json").read_text("utf-8"))
    if not recipe["lossless"] or recipe["rate"] != RATE or recipe["frames"] != COUNT:
        raise ValueError("Expected a numbered pass from render.py.")
    dimensions = (recipe["w"], recipe["h"])
    selected = list(range(first, stop))
    track = read_track(directory)
    if sorted(track) != selected:
        raise ValueError("Missing or extra camera samples.")
    if match:
        reference_directory = take_path(match)
        previous = json.loads((reference_directory / "sources.json").read_text("utf-8"))
        for key in ("rate", "frames", "beats"):
            if recipe[key] != previous[key]:
                raise ValueError(f"Timing mismatch for {key}.")
        if previous["lossless"]:
            for key in ("w", "h", "samples", "ss"):
                if recipe[key] != previous[key]:
                    raise ValueError(f"Alternate plate mismatch for {key}.")
        for name, checksum in recipe["sha256"].items():
            if not name.lower().endswith(".glb") and previous["sha256"].get(name) != checksum:
                raise ValueError(f"Different renderer input in the reference take: {name}.")
        reference = read_track(reference_directory)
        for index in selected:
            if reference.get(index) != track[index]:
                raise ValueError(f"Camera or flight mismatch at frame {index}.")
        print("All requested positions, orientations, lens values and flight distances match.")

    if len(list(directory.glob("????.png"))) != len(selected):
        raise ValueError("Unexpected image count.")
    records = []
    for index in selected:
        path = directory / f"{index:04d}.png"
        with Image.open(path, formats=["PNG"]) as plate:
            if plate.size != dimensions or plate.mode not in {"RGB", "RGBA"}:
                raise ValueError(f"Invalid frame dimensions or format in {path}.")
            plate.verify()
        records.append({"frame": index, "sha256": digest(path), "bytes": path.stat().st_size})
    if len({record["sha256"] for record in records}) != len(records):
        raise ValueError("Duplicate frames in a continuous move.")
    (directory / "verified.json").write_text(json.dumps(records, indent=2), "utf-8")
    print(f"Verified {len(records)} unique frames at {dimensions[0]} × {dimensions[1]}.")
    return dimensions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("take")
    parser.add_argument("--match", help="Check every camera key against this preview or alternate take.")
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--stop", type=int, default=COUNT)
    parser.add_argument("--audit", action="store_true", help="Check the sources and skip encoding.")
    args = parser.parse_args()
    if not 0 <= args.first < args.stop <= COUNT:
        parser.error("Frame range must fit the shot.")
    directory = take_path(args.take)
    size = audit(directory, args.first, args.stop, args.match)
    if args.audit:
        return

    temp = directory / "master.tmp.mp4"
    count = args.stop - args.first
    command = [
        "ffmpeg", "-v", "error", "-nostdin", "-y", "-framerate", str(RATE),
        "-start_number", str(args.first), "-i", str(directory / "%04d.png"),
        "-frames:v", str(count), *encode_settings(True), str(temp),
    ]
    subprocess.run(command, check=True)
    report = verify_clip(temp, *size, count)
    temp.replace(directory / "aurelian.mp4")
    (directory / "master.json").write_text(json.dumps(report, indent=2), "utf-8")
    print(report)


if __name__ == "__main__":
    main()

