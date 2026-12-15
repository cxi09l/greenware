"""Wrap Studio's own model snapshot in a Workspace for a fresh local process.

Studio's CLI can run a script on a local place. SerializationService accepts
the model, but refuses Workspace. Preserve every native property byte. Add a
service instance and reparent the roots in the hierarchy, only in our test
fixture. See https://dom.rojo.space/binary.html for the INST and PRNT layouts.
"""
from __future__ import annotations

from struct import pack, unpack_from


def _plain(data: bytes, size: int) -> bytes:
    """Decode a single native LZ4 block of referents. No dictionaries or frames."""
    out = bytearray()
    i = 0

    def length(value):
        nonlocal i
        if value == 15:
            while True:
                n = data[i]
                i += 1
                value += n
                if n < 255:
                    break
        if len(out) + value > size:
            raise ValueError("Overlong Studio PRNT")
        return value

    while i < len(data):
        token = data[i]
        i += 1
        n = length(token >> 4)
        out.extend(data[i:i+n])
        i += n
        if i == len(data):
            break
        offset, = unpack_from("<H", data, i)
        i += 2
        if not 0 < offset <= len(out):
            raise ValueError("Bad Studio PRNT offset")
        for _ in range(length(token & 15) + 4):
            out.append(out[-offset])
    if len(out) != size:
        raise ValueError("Incomplete Studio PRNT")
    return bytes(out)


def _decode(data):
    n = len(data) // 4
    ref = 0
    for i in range(n):
        zig = int.from_bytes(data[i::n], "big")
        ref += (zig >> 1) ^ -(zig & 1)
        yield ref


def _encode(refs):
    rows = []
    last = 0
    for ref in refs:
        d = ref - last
        rows.append(((d << 1) ^ (d >> 31)).to_bytes(4, "big"))
        last = ref
    return b"".join(bytes(column) for column in zip(*rows))


def _chunk(tag, payload):
    return pack("<4sIII", tag, 0, len(payload), 0) + payload


def place(snapshot: bytes) -> bytes:
    if not snapshot.startswith(b"<roblox!\x89\xff\r\n\x1a\n\0\0"):
        raise ValueError("Expected Studio's native binary snapshot")
    classes, count = unpack_from("<II", snapshot, 16)
    if not 0 < count < 100_000 or not 0 < classes <= count:
        raise ValueError("Unexpected test snapshot size")
    output = bytearray(snapshot[:16] + pack("<II", classes + 1, count + 1) + snapshot[24:32])
    i = 32
    instances = 0
    wrapped = False
    while i < len(snapshot):
        tag, compressed, size, _ = unpack_from("<4sIII", snapshot, i)
        stop = i + 16 + (compressed or size)
        if stop > len(snapshot):
            raise ValueError("Incomplete snapshot")
        if tag == b"PRNT":
            if wrapped or size != 5 + 8 * count:
                raise ValueError("Unexpected Studio PRNT layout")
            rows = snapshot[i+16:stop]
            if compressed:
                rows = _plain(rows, size)
            if rows[:5] != pack("<BI", 0, count):
                raise ValueError("Unknown Studio PRNT version")
            kids = list(_decode(rows[5:5+4*count]))
            parents = list(_decode(rows[5+4*count:]))
            if sorted(kids) != list(range(count)) or -1 not in parents:
                raise ValueError("Unexpected Studio referents")
            parents = [count if v == -1 else v for v in parents]
            output.extend(_chunk(b"PRNT", pack("<BI", 0, count + 1)
                                 + _encode(kids + [count]) + _encode(parents + [-1])))
            wrapped = True
        else:
            output.extend(snapshot[i:stop])
        if tag == b"INST":
            instances += 1
            if instances == classes:
                output.extend(_chunk(b"INST", pack("<II9sBI", classes, 9, b"Workspace", 1, 1)
                                     + _encode([count]) + b"\1"))
        i = stop
    if not wrapped or instances != classes or not output.endswith(b"</roblox>"):
        raise ValueError("Incomplete hierarchy")
    return bytes(output)
