"""Binary sidecar store for parts-2 records (<asset>.parts.bin).

Holds 4-byte-aligned little-endian NumPy buffers for mesh() parts and SHA-256-deduplicated PNG textures
for asset.material(). Every descriptor is bounds-, alignment-, dtype- and shape-checked before reading.
"""
from __future__ import annotations

import hashlib
import math
from typing import Any

import numpy as np

from greenware.record.limits import LIMITS

_DTYPES = {
    "f4": np.dtype("<f4"),
    "u4": np.dtype("<u4"),
}


class BinaryStore:
    """Packs typed NumPy arrays into one 4-byte-aligned binary buffer."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self._by_key: dict[tuple[str, str], tuple[int, int, str]] = {}

    def record_shape(self, shape) -> dict[str, Any]:
        """Commit one shape's buffers together, including the operands of a cut."""
        start = len(self._buf)
        try:
            return shape.to_record(store=self)
        except Exception:
            del self._buf[start:]
            self._by_key = {key: entry for key, entry in self._by_key.items() if entry[0] < start}
            raise

    def _align4(self) -> None:
        rem = len(self._buf) % 4
        if rem:
            self._buf.extend(b"\x00" * (4 - rem))

    def _append(self, raw: bytes, tag: str) -> tuple[int, int, str]:
        digest = hashlib.sha256(raw).hexdigest()
        key = (tag, digest)
        if key in self._by_key:
            return self._by_key[key]
        self._align4()
        offset = len(self._buf)
        if offset + len(raw) > LIMITS["binary_bytes"]:
            raise ValueError(f"binary parts data exceeds the {LIMITS['binary_bytes']:,} byte limit")
        self._buf.extend(raw)
        entry = (offset, len(raw), digest)
        self._by_key[key] = entry
        return entry

    def add_array(self, arr: np.ndarray, *, dtype: str) -> dict[str, Any]:
        if dtype not in _DTYPES:
            raise ValueError(f"unsupported binary dtype {dtype!r}")
        data = np.ascontiguousarray(arr, dtype=_DTYPES[dtype])
        raw = data.tobytes()
        offset, nbytes, _ = self._append(raw, f"arr:{dtype}")
        return {
            "offset": offset,
            "bytes": nbytes,
            "dtype": dtype,
            "shape": [int(d) for d in data.shape],
        }

    def add_bytes(self, raw: bytes, *, mime: str = "image/png") -> dict[str, Any]:
        if not raw:
            raise ValueError("embedded texture data is empty")
        if len(raw) > LIMITS["texture_bytes"]:
            raise ValueError(f"embedded texture exceeds the {LIMITS['texture_bytes']:,} byte limit")
        offset, nbytes, digest = self._append(bytes(raw), f"bin:{mime}")
        return {
            "offset": offset,
            "bytes": nbytes,
            "sha256": digest,
            "mime": mime,
        }

    def finish(self, asset_name: str) -> tuple[dict[str, Any] | None, bytes]:
        if not self._buf:
            return None, b""
        self._align4()
        blob = bytes(self._buf)
        meta = {
            "file": f"{asset_name}.parts.bin",
            "sha256": hashlib.sha256(blob).hexdigest(),
            "bytes": len(blob),
        }
        return meta, blob


class BinaryReader:
    """Validated read-only view of <asset>.parts.bin."""

    def __init__(self, data: bytes, *, expected_sha256: str | None = None,
                 expected_bytes: int | None = None) -> None:
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise ValueError("binary parts data must be bytes")
        raw = bytes(data)
        if len(raw) > LIMITS["binary_bytes"]:
            raise ValueError(f"binary parts file exceeds the {LIMITS['binary_bytes']:,} byte limit")
        if expected_bytes is not None and len(raw) != expected_bytes:
            raise ValueError(f"binary parts file is {len(raw)} bytes, expected {expected_bytes}")
        if expected_sha256 is not None and hashlib.sha256(raw).hexdigest() != expected_sha256:
            raise ValueError("binary parts file digest does not match the parts record")
        self._data = raw

    @property
    def size(self) -> int:
        return len(self._data)

    def read_array(self, desc: dict[str, Any], *, expected_dtype: str,
                   expected_cols: int | None = None, expected_rows: int | None = None) -> np.ndarray:
        if not isinstance(desc, dict):
            raise ValueError("binary array descriptor must be an object")
        dtype = desc.get("dtype")
        if dtype != expected_dtype or dtype not in _DTYPES:
            raise ValueError(f"expected binary dtype {expected_dtype!r}, got {dtype!r}")
        offset = desc.get("offset")
        nbytes = desc.get("bytes")
        shape = desc.get("shape")
        if (isinstance(offset, bool) or not isinstance(offset, int) or offset < 0 or offset % 4 != 0):
            raise ValueError("binary array offset must be a non-negative multiple of 4")
        if isinstance(nbytes, bool) or not isinstance(nbytes, int) or nbytes < 0:
            raise ValueError("binary array byte length must be a non-negative integer")
        if offset + nbytes > len(self._data):
            raise ValueError("binary array slice extends past the end of the binary parts file")
        if (not isinstance(shape, list) or not shape
                or any(isinstance(d, bool) or not isinstance(d, int) or d < 0 for d in shape)):
            raise ValueError("binary array shape must be a list of non-negative integers")
        dt = _DTYPES[dtype]
        expected_size = math.prod(shape) * dt.itemsize
        if expected_size != nbytes:
            raise ValueError(f"binary array byte length {nbytes} does not match shape {shape} of {dtype}")
        if expected_cols is not None:
            if len(shape) != 2 or shape[1] != expected_cols:
                raise ValueError(f"expected shape (n, {expected_cols}), got {shape}")
        if expected_cols is None and len(shape) != 1:
            raise ValueError("expected a one-dimensional binary array")
        if expected_rows is not None and shape[0] != expected_rows:
            raise ValueError(f"expected {expected_rows} rows, got {shape[0]}")
        arr = np.frombuffer(self._data, dtype=dt, count=math.prod(shape), offset=offset).reshape(shape)
        return arr.copy()

    def read_bytes(self, desc: dict[str, Any]) -> bytes:
        if not isinstance(desc, dict):
            raise ValueError("binary texture descriptor must be an object")
        offset = desc.get("offset")
        nbytes = desc.get("bytes")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0 or offset % 4 != 0:
            raise ValueError("binary texture offset must be a non-negative multiple of 4")
        if isinstance(nbytes, bool) or not isinstance(nbytes, int) or nbytes <= 0 or nbytes > LIMITS["texture_bytes"]:
            raise ValueError("binary texture byte length is out of bounds")
        if offset + nbytes > len(self._data):
            raise ValueError("binary texture slice extends past the end of the binary parts file")
        raw = self._data[offset:offset + nbytes]
        sha = desc.get("sha256")
        if sha is not None and hashlib.sha256(raw).hexdigest() != sha:
            raise ValueError("binary texture digest does not match its descriptor")
        return raw
