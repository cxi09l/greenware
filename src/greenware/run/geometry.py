"""Draw a received record in a time-limited local process with no author code or executable input."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from greenware.errors import GreenwareError
from greenware.record.received import RECORD_BYTES, bounded, refused

MAX_GEOMETRY = 1 << 30


def _transfer(stream, *, writing):
    """The local worker exchanges a fixed set of geometry types, plain values and numeric arrays."""
    from dataclasses import fields
    import numpy as np
    from greenware.draw.merge import Level, Primitive
    from greenware.draw.mesh import Mesh
    from greenware.draw.nodes import Node, Socket
    from greenware.record.schema import MovesRecord

    types = {kind.__name__: kind for kind in (Level, Primitive, Mesh, Node, Socket)}

    def encode(item):
        if isinstance(item, np.ndarray):
            np.save(stream, item, allow_pickle=False)
            if stream.tell() > MAX_GEOMETRY:
                raise refused("Received geometry exceeds 1 GiB.")
            return ["array"]
        if isinstance(item, bytes):
            stream.write(item)
            return ["bytes", len(item)]
        if type(item) in types.values():
            return [type(item).__name__, [encode(getattr(item, f.name)) for f in fields(item)]]
        if isinstance(item, MovesRecord):
            return ["motion", item.model_dump(mode="json", exclude_unset=True)]
        if isinstance(item, dict):
            return ["map", [[encode(k), encode(v)] for k, v in item.items()]]
        if isinstance(item, (tuple, list)):
            return ["tuple" if isinstance(item, tuple) else "list", [encode(x) for x in item]]
        return item.item() if isinstance(item, np.generic) else item

    def decode(item):
        if not isinstance(item, list):
            return item
        kind = item[0]
        if kind == "array":
            return np.load(stream, allow_pickle=False)
        payload = item[1]
        if kind == "bytes":
            if not 0 <= payload <= MAX_GEOMETRY or len(data := stream.read(payload)) != payload:
                raise ValueError
            return data
        if kind == "map":
            return {decode(k): decode(v) for k, v in payload}
        if kind == "motion":
            return MovesRecord.model_validate(payload)
        args = [decode(x) for x in payload]
        if kind == "list":
            return args
        if kind == "tuple":
            return tuple(args)
        return types[kind](*args)

    return encode if writing else decode


def _worker(merge):
    from greenware.ops.build import _geometry
    from greenware.record.limits import LIMITS
    from greenware.record.received import validate

    if sys.platform == "linux":
        import resource
        # One drawing process. The Docker worker has already exited.
        limit = 4 << 30
        _, hard = resource.getrlimit(resource.RLIMIT_AS)
        resource.setrlimit(resource.RLIMIT_AS, (min(limit, hard) if hard >= 0 else limit, hard))
    try:
        record, reader = validate(bounded(Path("record.json"), RECORD_BYTES),
                                  bounded(Path("data.bin"), LIMITS["binary_bytes"]))
        timings = {}
        final, levels = _geometry(record, reader, merge, timings, None, limited=True)
        with open("geometry.bin", "wb") as stream:
            table = _transfer(stream, writing=True)(levels)
        Path("final.json").write_text(final.model_dump_json(exclude_unset=True), encoding="utf-8")
        result = {"levels": table, "times": timings}
    except GreenwareError as exc:
        result = exc.to_json()
    except (ArithmeticError, AttributeError, IndexError, KeyError, MemoryError, OSError, RuntimeError,
            TypeError, ValueError) as exc:
        result = refused(f"Could not draw the received record ({type(exc).__name__}).").to_json()
    Path("answer.json").write_text(json.dumps(result, allow_nan=False), encoding="utf-8")


def draw_received(record, binary, merge, times, *, seconds=None):
    from greenware.record.schema import PartsRecord
    from greenware.run.native import TIMEOUT_S

    if seconds is None:
        seconds = TIMEOUT_S
    # Start in the private exchange directory with isolated Python imports. The
    # only inputs are a validated parts record, numeric data and a merge mode.
    script = ("import sys; sys.path.insert(0, sys.argv[1]); "
              "from greenware.run.geometry import _worker; _worker(sys.argv[2])")
    args = [sys.executable, "-I", "-B", "-c", script, str(Path(__file__).resolve().parents[2]), merge]
    env = {**os.environ, "GREENWARE_VIEW_IN_PROCESS": "1", "OPENBLAS_NUM_THREADS": "1",
           "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
    with TemporaryDirectory(prefix="gw-geometry-") as tmp:
        root = Path(tmp)
        try:
            (root / "record.json").write_text(record.model_dump_json(exclude_unset=True), encoding="utf-8")
            (root / "data.bin").write_bytes(binary)
            result = subprocess.run(args, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=seconds)
            if result.returncode:
                raise refused(f"Local drawing stopped with exit {result.returncode}.")
            answer = json.loads(bounded(root / "answer.json", RECORD_BYTES))
            if "error" in answer:
                err = answer["error"]
                raise GreenwareError(err["code"], err["message"], err.get("next") or "Request a smaller asset.")
            final = PartsRecord.model_validate_json(bounded(root / "final.json", RECORD_BYTES))
            if (root / "geometry.bin").stat().st_size > MAX_GEOMETRY:
                raise refused("Received geometry exceeds 1 GiB.")
            with (root / "geometry.bin").open("rb") as stream:
                levels = _transfer(stream, writing=False)(answer["levels"])
            for name, value in answer["times"].items():
                times[name] = times.get(name, 0.0) + value
            return final, levels
        except subprocess.TimeoutExpired:
            raise refused(f"Drawing the record took more than {seconds} seconds.") from None
        except (ArithmeticError, AttributeError, IndexError, KeyError, MemoryError, OSError, RuntimeError,
                TypeError, ValueError, EOFError):
            raise refused("The local drawing process could not complete the geometry.") from None
