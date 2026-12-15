"""Shared inputs and checks for the local Aurelian film tools."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
SITE = SOURCE.parents[2]
ROOT = SITE.parent
TAKES = SITE / ".local" / "films" / "aurelian"
RATE = 24
COUNT = 432


def take_path(name):
    """Keep paths under the local takes folder, including when resuming a shot."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError("Use a take name containing only letters, digits, underscores and dashes.")
    path = (TAKES / name).resolve()
    if not path.is_relative_to(TAKES.resolve()):
        raise ValueError("The take points outside the film output.")
    return path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_clip(path, width, height, count):
    report = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries",
        "stream=width,height,nb_frames,avg_frame_rate,duration,pix_fmt,bit_rate,"
        "color_space,color_primaries,color_transfer",
        "-of", "json", str(path),
    ])
    streams = json.loads(report)["streams"]
    if len(streams) != 1:
        raise ValueError("Expected exactly one silent video stream.")
    stream = streams[0]
    if (int(stream["nb_frames"]) != count or stream["avg_frame_rate"] != f"{RATE}/1"
            or (stream["width"], stream["height"]) != (width, height)
            or abs(float(stream["duration"]) - count / RATE) > .001):
        raise ValueError(f"Unexpected extent, cadence or duration in {stream}")
    if any(stream.get(k) != "bt709" for k in ("color_space", "color_primaries", "color_transfer")):
        raise ValueError(f"Missing Rec. 709 signalling in {stream}")
    return stream


def encode_settings(master):
    """Preserve Rec. 709 signalling on both the H.264 stream and MP4 container."""
    return [
        "-an", "-vf",
        "scale=out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd,"
        "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-g", "48",
        "-crf", "10" if master else "14", "-preset", "slow" if master else "fast",
        *(["-maxrate", "100M", "-bufsize", "150M"] if master else []),
        "-x264-params", "colorprim=bt709:transfer=bt709:colormatrix=bt709",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-movflags", "+faststart+write_colr", "-metadata", "title=Aurelian",
    ]


def read_track(take):
    """Recover a single timeline across independently rendered frame ranges."""
    records = {}
    for path in sorted(take.glob("track-????-????.json")):
        for sample in json.loads(path.read_text("utf-8")):
            index = sample["frame"]
            if records.setdefault(index, sample) != sample:
                raise ValueError(f"Conflicting camera settings at frame {index}")
    return records

