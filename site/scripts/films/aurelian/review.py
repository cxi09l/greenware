"""Decode and inspect a silent Aurelian movie at phone size and as complete frame sheets."""
import argparse
import json
import subprocess

import numpy as np
from PIL import Image

from common import COUNT, take_path, verify_clip


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("take")
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--stop", type=int, default=COUNT)
    args = parser.parse_args()
    if not 0 <= args.first < args.stop <= COUNT:
        parser.error("Frame range must fit the shot.")
    directory = take_path(args.take)
    path = directory / "aurelian.mp4"
    source = json.loads((directory / "sources.json").read_text("utf-8"))
    w, h = source["w"], source["h"]
    count = args.stop - args.first
    info = verify_clip(path, w, h, count)
    tall = h > w
    thumb = (90, 160) if tall else (144, 81)
    cols, rows = (12, 9) if tall else (9, 12)
    big = (240, 427) if tall else (360, 203)
    keys = [0, 34, 65, 84, 115, 146, 169, 196, 225, 250, 287, 306, 328, 348, 380, 431]
    if count != COUNT:
        keys = np.linspace(0, count - 1, min(16, count), dtype=int).tolist()
    contact = Image.new("RGB", (4 * big[0], 4 * big[1]))
    dims = (thumb[0] * cols, thumb[1] * rows)
    changes = []
    previous = None
    command = [
        "ffmpeg", "-v", "error", "-nostdin", "-hwaccel", "none", "-i", str(path),
        "-an", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
    ]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as decoder:
        for i in range(count):
            n = i % (cols * rows)
            if n == 0:
                grid = Image.new("RGB", dims)
            image = Image.frombytes("RGB", (w, h), decoder.stdout.read(w * h * 3))
            small = image.resize(thumb, Image.Resampling.LANCZOS)
            grid.paste(small, ((n % cols) * thumb[0], (n // cols) * thumb[1]))
            if i in keys:
                k = keys.index(i)
                contact.paste(image.resize(big, Image.Resampling.LANCZOS),
                              ((k % 4) * big[0], (k // 4) * big[1]))
            if n == cols * rows - 1 or i == count - 1:
                grid.save(directory / f"strip{i // (cols * rows)}.jpg", quality=92, subsampling=0)
            sample = np.asarray(small, dtype=np.float32)
            if previous is not None:
                changes.append(float(np.mean(np.abs(sample - previous))))
            previous = sample
        if decoder.stdout.read() or decoder.wait():
            raise ValueError("Unexpected decoder output.")
    contact.save(directory / "frames.jpg", quality=96, subsampling=0)
    print(info)
    if changes:
        if min(changes) <= .02:
            raise ValueError(f"Inspect a possible freeze at frame {np.argmin(changes) + args.first + 1}.")
        print("Largest change at frame", np.argmax(changes) + args.first + 1)


if __name__ == "__main__":
    main()

