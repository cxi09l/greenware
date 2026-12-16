"""One prepared local trial. Treat the configuration and adapter like executable code."""
import argparse
import hashlib
import json
import math
import re
import struct
import subprocess
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

FIELDS = ("tool", "tool_version", "harness", "harness_version", "model", "effort", "brief", "camera")
RATES = ("input", "read", "write", "output")


def count(value):
    if type(value) is not int or value < 0:
        raise ValueError("expected a non-negative integer")
    return value


def price(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("bad price") from exc
    if not number.is_finite() or not 0 <= number < 1_000_000_000:
        raise ValueError("invalid rate")
    return number


def account(usage, rates):
    """Input includes reads and writes. Output includes any reasoning exactly once."""
    total = count(usage["input"])
    output = count(usage["output"])
    reasoning = usage.get("reasoning")
    if reasoning is not None and count(reasoning) > output:
        raise ValueError("reasoning exceeds output")
    read, write = usage.get("read"), usage.get("write")
    for value in (read, write):
        if value is not None:
            count(value)
    if (read or 0) + (write or 0) > total:
        raise ValueError("cache counts exceed input")
    result = dict(input=total, output=output, reasoning=reasoning, read=read, write=write,
                  uncached=None, hit_fraction=None, estimated_usd=None)
    if read is not None and write is not None:
        uncached = total - read - write
        cost = sum(price(rates[k]) * n for k, n in zip(RATES, (uncached, read, write, output)))
        result.update(uncached=uncached, hit_fraction=read / total if total else None,
                      estimated_usd=str(cost / 1_000_000))
    return result


def label(value):
    if not isinstance(value, str) or value.endswith((" ", ".")) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+ -]{0,79}", value):
        raise ValueError("use short public labels without paths")
    return value


def file_hash(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("expected a regular file")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inspect_export(path):
    # Detect a complete GLB container, including an addressable JSON chunk.
    # Semantic validation and matching the brief require separate reviews.
    if path.is_symlink() or not path.is_file():
        return None
    try:
        with path.open("rb") as f:
            magic, version, size, length, kind = struct.unpack("<4sIII4s", f.read(20))
            if (magic != b"glTF" or version != 2 or size != path.stat().st_size or kind != b"JSON"
                    or length > min(size - 20, 16_777_216) or length % 4):
                return None
            doc = json.loads(f.read(length))
            if not isinstance(doc, dict) or not doc.get("meshes"):
                return None
        return file_hash(path)
    except (OSError, ValueError, RecursionError, struct.error):
        return None


@contextmanager
def exclusive(root):
    lock = root / ".running"
    lock.mkdir()
    try:
        yield
    finally:
        lock.rmdir()


def metrics(path, rates):
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 65536:
        raise ValueError("missing or oversized metrics")
    data = json.loads(path.read_bytes())
    builds = data["build_seconds"]
    if not isinstance(builds, list) or any(type(t) not in (float, int) or not math.isfinite(t) or t < 0
                                           for t in builds):
        raise ValueError("invalid build intervals")
    return dict(tokens=account(data, rates), build_seconds=builds, attempts=len(builds),
                retries=max(0, len(builds) - 1))


def run(config, root, workspace):
    if not workspace.is_dir() or root == workspace or workspace in root.parents or root in workspace.parents:
        raise ValueError("keep the evidence root outside the prepared workspace")
    trial = label(config["id"])
    phase = config["phase"]
    if phase not in ("initial", "revision", "recovery"):
        raise ValueError("unknown phase")
    if type(config["assisted"]) is not bool:
        raise ValueError("record assistance explicitly")
    parent = label(config["parent"]) if phase != "initial" else None
    if parent == trial:
        raise ValueError("a trial cannot resume itself")
    rates = {key: str(price(config["usd_per_million"][key])) for key in RATES}
    command = config["command"]
    if not isinstance(command, list) or not command or not all(isinstance(x, str) for x in command):
        raise ValueError("command must be an argv list")
    report = {key: label(config[key]) for key in FIELDS}
    inputs = {}
    for kind, value in config["inputs"].items():
        p = (workspace / value).resolve(strict=True)
        if workspace not in p.parents:
            raise ValueError("inputs must be inside the workspace")
        inputs[label(kind)] = file_hash(p)
    required = {"prompt", "camera"} | ({"source"} if parent else set())
    if not required.issubset(inputs):
        raise ValueError("missing brief, camera or parent source")
    checks = config["checks"]
    if not isinstance(checks, dict) or not checks or any(v is not True for v in checks.values()):
        raise ValueError("preflight incomplete")
    report.update(id=trial, phase=phase, parent=parent, assisted=config["assisted"], inputs=inputs,
                  checks=sorted(map(label, checks)), usd_per_million=rates, rates_date=label(config["rates_date"]))
    export, stats = workspace / "result.glb", workspace / "metrics.json"
    if any(p.exists() or p.is_symlink() for p in (export, stats)):
        raise ValueError("use a fresh workspace")
    root.mkdir(parents=True, exist_ok=True)
    with exclusive(root):
        if parent and not (root / parent / "receipt.json").is_file():
            raise ValueError("missing parent receipt")
        dest = root / trial
        dest.mkdir()
        first = None
        report["started_utc"] = datetime.now(timezone.utc).isoformat()
        with (dest / "private.log").open("xb") as out:
            start = time.perf_counter()
            try:
                child = subprocess.Popen(command, cwd=workspace, stdout=out, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL)
            except OSError:
                report["exit"] = None
            else:
                try:
                    while child.poll() is None:
                        if first is None and inspect_export(export):
                            first = time.perf_counter() - start
                        try:
                            child.wait(timeout=.1)
                        except subprocess.TimeoutExpired:
                            pass
                finally:
                    if child.poll() is None:
                        child.terminate()
                        child.wait()
                report["exit"] = child.returncode
            wall = time.perf_counter() - start
        glb = inspect_export(export)
        report.update(wall_seconds=wall, first_export_seconds=wall if first is None and glb else first,
                      exported_sha256=glb, exported=bool(glb and report["exit"] == 0))
        try:
            report.update(metrics(stats, rates))
            report["accounted"] = True
        except (ValueError, KeyError, TypeError, OverflowError, OSError, RecursionError):
            report["accounted"] = False
        (dest / "receipt.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("workspace", type=Path)
    args = parser.parse_args()
    data = run(json.loads(args.config.read_bytes()), args.root.resolve(), args.workspace.resolve())
    print(json.dumps(data))
    raise SystemExit(0 if data["exported"] and data["accounted"] else 1)
