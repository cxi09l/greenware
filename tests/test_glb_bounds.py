"""GLB-BOUNDS: the importers' shared GLB reader refuses a GLB whose bytes do not cover what its JSON describes.

A cabinet GLB with its binary chunk halved, and its chunk and
file lengths rewritten to agree, passed `read_glb`. Blender then imported it as FINISHED, with an empty door and
drawer and 498 of the case's 540 polygons. The reader is the one Blender's and Unreal's importers load, so the
refusal comes in `read_glb`, before either makes anything."""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "importers" / "shared"))
from greenware_glb import GlbError, read_glb  # noqa: E402
from helpers.three_ways import sdk  # noqa: E402


def _parts(data: bytes) -> tuple[dict, bytes]:
    json_len, _ = struct.unpack_from("<II", data, 12)
    doc = json.loads(data[20:20 + json_len])
    at = 20 + json_len
    bin_len, _ = struct.unpack_from("<II", data, at)
    return doc, data[at + 8:at + 8 + bin_len]


def _glb(doc: dict, binary: bytes) -> bytes:
    js = json.dumps(doc).encode()
    js += b" " * (-len(js) % 4)
    body = struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(binary), 0x004E4942) + binary
    return struct.pack("<III", 0x46546C67, 2, 12 + len(body)) + body


@pytest.fixture
def box(workspace) -> tuple[dict, bytes]:
    r = sdk("build", program="programs/box.gw.py")
    return _parts((workspace / r["bundle"] / "box.glb").read_bytes())


def test_the_built_box_reads_and_a_rewrite_of_it_still_reads(box):
    doc, binary = box
    glb = read_glb(_glb(doc, binary))
    assert len(glb.primitives()[0]["POSITION"]) == 24


def test_a_binary_chunk_shorter_than_the_buffer_is_refused(box):
    doc, binary = box
    with pytest.raises(GlbError, match="binary chunk holds"):
        read_glb(_glb(doc, binary[: len(binary) // 2 // 4 * 4]))


def test_a_buffer_view_past_the_buffer_is_refused(box):
    doc, binary = box
    doc["bufferViews"][-1]["byteLength"] += 4
    with pytest.raises(GlbError, match="buffer view"):
        read_glb(_glb(doc, binary))


def test_an_accessor_past_its_view_is_refused(box):
    doc, binary = box
    doc["accessors"][0]["count"] += 1
    with pytest.raises(GlbError, match="accessor 0"):
        read_glb(_glb(doc, binary))


def test_a_chunk_that_runs_past_the_file_is_refused(box):
    doc, binary = box
    data = bytearray(_glb(doc, binary))
    json_len, _ = struct.unpack_from("<II", data, 12)
    struct.pack_into("<I", data, 20 + json_len, len(binary) + 64)  # the binary chunk claims more than is there
    with pytest.raises(GlbError, match="past the end"):
        read_glb(bytes(data))


def _set(doc: dict, path: str, value) -> None:
    *keys, last = path.split(".")
    node = doc
    for key in keys:
        node = node[int(key)] if key.isdigit() else node[key]
    node[int(last) if last.isdigit() else last] = value


@pytest.mark.parametrize("path, value", [
    ("bufferViews.0.byteOffset", -4),      # a view that starts before the buffer
    ("bufferViews.0.byteLength", -4),
    ("accessors.0.byteOffset", -12),       # an accessor that starts before its view
    ("accessors.0.count", -1),
    ("accessors.0.count", 0),              # glTF's minimum is 1
    ("accessors.0.bufferView", 99),        # a view the GLB does not have
    ("accessors.0.componentType", 5130),   # double, which glTF does not allow
    ("accessors.0.type", "MAT9"),
])
def test_negative_missing_and_unknown_ranges_are_refused_as_glb_errors(box, path, value):
    """The advisor's catch on c085ce2: negative offsets and counts passed the bounds check, and `accessor()` then
    sliced short or from the end; a missing view or unknown type raised IndexError or KeyError, not GlbError."""
    doc, binary = box
    _set(doc, path, value)
    with pytest.raises(GlbError):
        read_glb(_glb(doc, binary))


def test_a_stride_narrower_than_its_element_is_refused(box):
    doc, binary = box
    view = doc["bufferViews"][doc["accessors"][0]["bufferView"]]
    view["byteStride"] = 4  # positions are 12 bytes each
    with pytest.raises(GlbError, match="stride"):
        read_glb(_glb(doc, binary))
