"""Route replay for wave 0: build one program through the SDK, the CLI and a real stdio MCP server, compare the
identities, import each route's bundle into the named engines through that same route, and (with --concurrent) run
overlapping matrix requests on one bundle and on a distinct bundle. Writes <out>/replay.json and copies pictures.

    python replay.py <program.gw.py> <out-dir> [--concurrent] [--overlap-routes cli sdk mcp]
                     [--engines unreal unity godot blender three]

Every matrix request keeps the JSON it returned itself, its own start and end times, and the digests of its
receipts and pictures, read and copied as soon as it returns. With no engines named, only the builds run.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

IDS = ("source", "fingerprint", "output_id", "bundle_generation")
ROUTES = ("sdk", "cli", "mcp")
PNG = b"\x89PNG\r\n\x1a\n"

NOTES = [
    "matrix holds the bundle's lock for the whole request (open_bundle -> bundle_session -> "
    "path_lock(folder, 'bundle') in greenware/bundle/read.py and bundle/storage.py). Two requests on one bundle "
    "therefore run one after the other: the second waits for the lock. Only requests on distinct bundles do "
    "their engine work at the same time.",
    "A request's start and end are wall-clock times in this script, so a same-bundle request's window includes its "
    "wait for the lock. Two such windows overlapping does not mean their engine work overlapped; work_window "
    "estimates the engine work as the end minus the engines' own timing_s.",
    "A receipt's bundle_generation is written by Greenware (greenware/ops/matrix.py sets it after reading the "
    "engine's receipt), not reported by the engine. What the engine vouches for is `loaded`: each GLB file its "
    "importer loaded, with the SHA-256 and byte length taken inside the engine, which matrix checks against the "
    "bundle's own files. The asset name in the receipt is the engine's own.",
    "Two requests on one bundle publish to the same matrix/<engine>/ folder. Each engine writes into a folder of "
    "its request's own, and each finished file is put in place with one atomic replace, so a file there is always "
    "whole and never missing while a later request runs. Each answer carries the SHA-256 of its own receipt and "
    "picture (files_sha256), taken before the bundle's lock was freed. Each request's files are hashed and copied "
    "right after it returns; files_from says by digest whether they are this request's own or a later request's.",
    "Over MCP, the pictures sent are the bytes matrix took under the lock; mcp_images_own says whether their "
    "digests are the answer's own.",
]


def now(t0: float) -> tuple[str, float]:
    t = time.time()
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="milliseconds"), round(t - t0, 3)


def cli(ws: Path, op: str, *args: str) -> dict:
    r = subprocess.run([sys.executable, "-m", "greenware", op, "--json", *args], cwd=ws, capture_output=True,
                       text=True, encoding="utf-8")
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return {"error": {"code": "CLI", "message": (r.stdout + r.stderr)[-800:]}}


async def mcp_calls(ws: Path, calls: list[tuple[str, dict]]) -> list[dict]:
    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport

    # A stdio MCP client passes only a few safe variables by default; the server needs the caller's environment
    # (the engine paths, and the display a picture is drawn on), as a harness's own server does.
    transport = StdioTransport(command=sys.executable, args=["-m", "greenware", "mcp", "--workspace", str(ws)],
                               cwd=str(ws), env=dict(os.environ))
    import base64

    out = []
    async with Client(transport, timeout=3600) as client:
        for name, arguments in calls:
            res = await client.call_tool(name, arguments, raise_on_error=False)
            body = json.loads(res.content[0].text)
            if name == "matrix":  # the digests of the pictures MCP sent, beside the answer they came with
                body["_mcp_images_sha256"] = [hashlib.sha256(base64.b64decode(c.data)).hexdigest()
                                              for c in res.content if getattr(c, "type", None) == "image"]
            out.append(body)
    return out


def sdk(ws: Path, op: str, **kw) -> dict:
    """In this process. main() works in ws, so SDK threads need not change the folder each time."""
    import greenware
    from greenware.errors import GreenwareError

    assert Path.cwd() == ws.resolve(), "the SDK route runs with the workspace as the current folder"
    try:
        return getattr(greenware, op)(**kw).model_dump(mode="json")
    except GreenwareError as e:
        return e.to_json()


def issue(route: str, ws: Path, bundle: str, engines: list[str]) -> dict:
    """One matrix request through one route: the only part that talks to engines. Tests replace it."""
    if route == "sdk":
        return sdk(ws, "matrix", bundle=bundle, engines=engines)
    if route == "cli":
        return cli(ws, "matrix", "--bundle", bundle, *[x for e in engines for x in ("--engines", e)])
    if route == "mcp":
        (res,) = asyncio.run(mcp_calls(ws, [("matrix", {"bundle": bundle, "engines": engines})]))
        return res
    raise ValueError(f"unknown route {route}")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(result: dict, ws: Path, keep: Path, tag: str, t0: float) -> dict:
    """Hash and copy this request's receipts and pictures, now, before anything else can replace them."""
    files = {}
    for rep in result.get("engines") or []:
        e = rep.get("engine")
        try:
            files[e] = _engine_files(rep, result, ws, keep, tag, t0)
        except OSError as err:  # another request may be replacing the file right now
            files[e] = {"receipt": None, "picture": rep.get("picture") or None, "picture_sha256": None,
                        "receipt_generation": None, "receipt_asset": None, "receipt_written_s": None,
                        "read_error": f"{type(err).__name__}: {err}"}
    return files


def _engine_files(rep: dict, result: dict, ws: Path, keep: Path, tag: str, t0: float) -> dict:
    e = rep.get("engine")
    own = rep.get("files_sha256") or {}
    row = {"receipt": None, "receipt_sha256": None, "receipt_generation": None, "receipt_asset": None,
           "receipt_written_s": None, "picture": rep.get("picture") or None, "picture_sha256": None,
           "answer_receipt_sha256": own.get("receipt"), "answer_picture_sha256": own.get("picture")}
    rec = Path(rep["receipt"]) if rep.get("receipt") else Path(result.get("bundle", "")) / "matrix" / e / "receipt.json"
    rec = rec if rec.is_absolute() else ws / rec
    if rec.is_file():
        data = rec.read_bytes()
        row["receipt"] = rec.relative_to(ws).as_posix() if rec.is_relative_to(ws) else rec.as_posix()
        row["receipt_sha256"] = hashlib.sha256(data).hexdigest()
        row["receipt_written_s"] = round(rec.stat().st_mtime - t0, 3)
        (keep / f"{tag}.{e}.receipt.json").write_bytes(data)
        try:
            body = json.loads(data)
            row["receipt_generation"], row["receipt_asset"] = body.get("bundle_generation"), body.get("asset")
        except (json.JSONDecodeError, AttributeError):
            pass
    if rep.get("picture"):
        p = Path(rep["picture"])
        p = p if p.is_absolute() else ws / p
        if p.is_file():
            data = p.read_bytes()
            if data[:8] == PNG:
                row["picture_sha256"] = hashlib.sha256(data).hexdigest()
                (keep / f"{tag}.{e}.png").write_bytes(data)
    return row


def request(label: str, route: str, bundle: str, engines: list[str], *, ws: Path, keep: Path, t0: float,
            issue=issue) -> dict:
    """Issue one matrix request and keep what it returned, when, and its own files."""
    started_at, start_s = now(t0)
    try:
        result = issue(route, ws, bundle, engines)
    except Exception as e:  # a route that breaks is a result to keep, not a reason to lose the others
        result = {"error": {"code": type(e).__name__, "message": str(e)[-800:]}}
    ended_at, end_s = now(t0)
    files = snapshot(result, ws, keep, label, t0)
    _, read_s = now(t0)
    engine_seconds = round(sum(float(r.get("timing_s") or 0) for r in result.get("engines") or []), 3)
    return {"label": label, "route": route, "bundle": bundle, "engines_asked": list(engines),
            "started_at": started_at, "ended_at": ended_at, "start_s": start_s, "end_s": end_s,
            "seconds": round(end_s - start_s, 3), "engine_seconds": engine_seconds,
            "work_window": [round(end_s - engine_seconds, 3), end_s], "read_s": read_s,
            "result": result, "files": files}


def _by_digest(rec: dict, records: list[dict]) -> bool:
    """Where the answers carry their own files' digests, say whose files were read, by digest. False when they
    do not (an older Greenware), so files_from falls back to the times."""
    rows = rec.get("files", {})
    if not rows or not all(r.get("answer_picture_sha256") or r.get("answer_receipt_sha256") for r in rows.values()):
        return False
    peers = [o for o in records if o is not rec and o["bundle"] == rec["bundle"]]
    for e, row in rows.items():
        found = {"picture": row.get("picture_sha256"), "receipt": row.get("receipt_sha256")}
        owners = {}
        for kind, digest in found.items():
            if digest is None:
                owners[kind] = None
            elif digest == row.get(f"answer_{kind}_sha256"):
                owners[kind] = rec["label"]
            else:
                owners[kind] = next((o["label"] for o in peers
                                     if digest == o.get("files", {}).get(e, {}).get(f"answer_{kind}_sha256")), "unknown")
        row["owners"] = owners
        row["replaced_by_peer"] = any(v not in (None, rec["label"]) for v in owners.values())
        if owners["picture"] is None or owners["receipt"] is None:
            row["files_from"] = "missing: no receipt or picture on disk when read"
        elif not row["replaced_by_peer"]:
            row["files_from"] = "this request's own, by digest"
        else:
            row["files_from"] = ("not this request's: by digest, " + ", ".join(
                f"the {kind} is {who}'s" if who != "unknown" else f"the {kind} is no request's in this run"
                for kind, who in owners.items() if who != rec["label"]))
    return True


def files_from(records: list[dict]) -> None:
    """Say, per request and engine, whose files were on disk when this request's were read. Run it before judge.

    By digest, where each answer gives its own files' SHA-256. Otherwise by time: then a request waiting on the
    bundle's lock was seen to remove the old receipt and picture as soon as it took an engine's folder, which could be
    before the request ahead of it had returned and read its files."""
    for rec in records:
        if _by_digest(rec, records):
            continue
        others = [o for o in records if o is not rec and o["bundle"] == rec["bundle"]
                  and o["start_s"] <= rec["read_s"] and o["end_s"] >= rec["end_s"]]
        names = ", ".join(o["label"] for o in others)
        for row in rec.get("files", {}).values():
            gone = row.get("receipt") is None or bool(row.get("picture") and not row.get("picture_sha256"))
            newer = row.get("receipt_written_s") is not None and row["receipt_written_s"] > rec["end_s"]
            row["replaced_by_peer"] = bool(others) and (gone or newer)
            if row["replaced_by_peer"]:
                row["files_from"] = (f"not this request's: {names} on this bundle was running and had "
                                     + ("removed them" if gone else "written them after this one returned"))
            elif gone:
                row["files_from"] = "no receipt or picture on disk when read"
            elif not others:
                row["files_from"] = "this request: no other request on this bundle was running when they were read"
            else:
                row["files_from"] = (f"this request, by time: written before it returned; {names} on this bundle "
                                     "was waiting or running when they were read")


def judge(rec: dict, want_generation: str | None, want_asset: str | None) -> dict:
    """Per engine and overall: ok only when the engine is ok, with no mismatches, its own picture, and a receipt
    naming the bundle's generation and asset. Where files_from found this request's files already removed or
    replaced by another request on this bundle, ok rests on the returned JSON alone, and `checked` says so."""
    result, rows = rec["result"], {}
    reports = {r.get("engine"): r for r in result.get("engines") or []}
    for e in rec["engines_asked"]:
        rep, f = reports.get(e) or {}, rec["files"].get(e, {})
        mismatches = len(rep.get("mismatches") or [])
        said_ok = bool(rep.get("ok")) and mismatches == 0
        if f.get("replaced_by_peer"):
            ok = said_ok and bool(rep.get("picture"))
            checked = "the returned JSON only: the files on disk were not this request's"
        elif f.get("owners") and None in f["owners"].values():
            ok = said_ok and bool(rep.get("picture"))
            checked = "the returned JSON only: a file was missing when read"
        else:
            ok = (said_ok and bool(f.get("picture_sha256")) and f.get("receipt_generation") == want_generation
                  and f.get("receipt_asset") == want_asset)
            checked = "the returned JSON and this request's own files"
        rows[e] = {"ok": ok, "checked": checked, "engine_ok": rep.get("ok"), "mismatches": mismatches,
                   "error": rep.get("error"), "timing_s": rep.get("timing_s"),
                   "generation_matches_build": f.get("receipt_generation") == want_generation,
                   "asset_matches_build": f.get("receipt_asset") == want_asset, **f}
    rec["engines"] = rows
    rec["ok"] = (bool(result.get("ok")) and not result.get("error") and set(reports) == set(rec["engines_asked"])
                 and all(r["ok"] for r in rows.values()))
    sent = result.get("_mcp_images_sha256")
    if sent is not None:  # MCP: the pictures sent must be the answer's own, by digest
        own = ([result["sheet_sha256"]] if result.get("sheet") else
               [(r.get("files_sha256") or {}).get("picture") for r in result.get("engines") or [] if r.get("picture")])
        rec["mcp_images_own"] = bool(sent) and sent == own
        rec["ok"] = rec["ok"] and rec["mcp_images_own"]
    return rec


def pictures_present(records: list[dict]) -> dict:
    """Per request: whether every engine's picture was on disk, whole, when the request read it."""
    return {r["label"]: all(row.get("picture_sha256") for row in r.get("files", {}).values()) for r in records}


def overlaps(records: list[dict], window: str = "span") -> list[dict]:
    """Every pair of requests whose times overlap: by their whole span, or by their estimated work window."""
    def span(r):
        return (r["start_s"], r["end_s"]) if window == "span" else tuple(r["work_window"])

    out = []
    for i, a in enumerate(records):
        for b in records[i + 1:]:
            (a0, a1), (b0, b1) = span(a), span(b)
            both = round(min(a1, b1) - max(a0, b0), 3)
            if both > 0:
                out.append({"pair": [a["label"], b["label"]], "seconds": both,
                            "same_bundle": a["bundle"] == b["bundle"]})
    return out


def pictures_identical(records: list[dict]) -> dict:
    """Per engine: whether these requests' pictures are byte-identical. Recorded, not required: Blender's
    pictures differ from run to run."""
    engines = dict.fromkeys(e for r in records for e in r.get("engines", {}))
    return {e: len({r["engines"].get(e, {}).get("picture_sha256") for r in records}) == 1
            and all(r["engines"].get(e, {}).get("picture_sha256") for r in records) for e in engines}


def overlapping(specs: list[tuple[str, str, str]], engines: list[str], *, ws: Path, keep: Path, t0: float,
                issue=issue) -> list[dict]:
    """Start every (label, route, bundle) request at once, each on its own thread (a CLI subprocess, an MCP
    client, or the SDK in this process), and keep each one's own record."""
    out: dict[str, dict] = {}
    gate = threading.Barrier(len(specs))

    def one(label, route, bundle):
        gate.wait()
        out[label] = request(label, route, bundle, engines, ws=ws, keep=keep, t0=t0, issue=issue)

    threads = [threading.Thread(target=one, args=spec) for spec in specs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return [out[label] for label, _, _ in specs]


def where_run() -> dict:
    """The commit of the checkout this runs in, the machine and Greenware's version."""
    import greenware

    info = {"commit": None, "git_dirty": None, "platform": platform.platform(), "python": platform.python_version(),
            "greenware_version": getattr(greenware, "__version__", None)}
    try:
        from importlib.metadata import version

        info["greenware_version"] = version("greenware")
    except Exception:
        pass
    for folder in (Path(greenware.__file__).resolve().parent, Path.cwd()):
        try:
            head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=folder, capture_output=True, text=True)
            if head.returncode == 0:
                info["commit"] = head.stdout.strip()
                status = subprocess.run(["git", "status", "--porcelain"], cwd=folder, capture_output=True, text=True)
                info["git_dirty"] = bool(status.stdout.strip()) if status.returncode == 0 else None
                break
        except OSError:
            break
    if info["commit"] is None:
        info["commit_note"] = "Greenware is not in a git checkout here (an extracted archive has no history)"
    return info


def main(argv: list[str] | None = None, issue=issue) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("program")
    ap.add_argument("out")
    ap.add_argument("--concurrent", action="store_true", help="also run overlapping matrix requests")
    ap.add_argument("--overlap-routes", nargs="+", choices=ROUTES, default=["cli"],
                    help="routes for the overlapping requests: cli subprocesses, sdk threads, mcp clients")
    ap.add_argument("--commit", help="the commit this run is meant to test, recorded beside git's own HEAD; where "
                                     "this is not a git checkout (an extracted archive), the only record of it")
    ap.add_argument("--engines", nargs="*", default=["unreal", "unity", "godot", "blender", "three"],
                    help="engines to import into; none runs only the builds")
    a = ap.parse_args(argv)
    program = Path(a.program).resolve()
    keep = Path(a.out).resolve()
    ws = keep / "ws"
    if keep.exists():
        shutil.rmtree(keep)
    (ws / "programs").mkdir(parents=True)
    name = program.name
    shutil.copyfile(program, ws / "programs" / name)
    prog = f"programs/{name}"
    here = os.getcwd()
    os.chdir(ws)
    try:
        return _run(a, ws, keep, name, prog, issue)
    finally:
        os.chdir(here)


def _run(a, ws: Path, keep: Path, name: str, prog: str, issue) -> int:
    t0 = time.time()
    report: dict = {"program": name, "engines": a.engines, "run": where_run(),
                    "started_at": datetime.fromtimestamp(t0, timezone.utc).isoformat(timespec="milliseconds"),
                    "notes": NOTES, "builds": {}, "matrix": {}}

    b_sdk = sdk(ws, "build", program=prog, out="out_sdk")
    b_cli = cli(ws, "build", "--program", prog, "--out", "out_cli")
    (b_mcp,) = asyncio.run(mcp_calls(ws, [("build", {"program": prog, "out": "out_mcp"})]))
    builds = {"sdk": b_sdk, "cli": b_cli, "mcp": b_mcp}
    for route, b in builds.items():
        report["builds"][route] = {k: b.get(k) for k in IDS} | {"error": b.get("error"), "warnings": b.get("warnings"),
                                                                 "bundle": b.get("bundle"), "asset": b.get("asset")}
    same = {k: len({json.dumps(b.get(k)) for b in builds.values()}) == 1 for k in ("source", "fingerprint", "output_id")}
    report["identities_equal"] = same
    ok = all(same.values()) and all(not b.get("error") for b in builds.values())
    run = report["run"]
    run["commit_stated"] = a.commit
    if a.commit and run["commit"]:
        # A stated commit that is not the checkout's HEAD would label the evidence wrongly.
        run["commit_agrees"] = run["commit"].startswith(a.commit.lower())
        ok = ok and run["commit_agrees"]

    if ok and not a.engines:
        report["notes"] = NOTES + ["No engines were named, so no matrix request ran."]
    if ok and a.engines:
        stem = Path(name).stem.split(".")[0]
        t = time.time()
        for route in ROUTES:
            rec = request(f"{stem}.{route}", route, builds[route]["bundle"], a.engines, ws=ws, keep=keep, t0=t0,
                          issue=issue)
            report["matrix"][route] = rec
        files_from(list(report["matrix"].values()))
        for route, rec in report["matrix"].items():
            judge(rec, builds[route]["bundle_generation"], builds[route].get("asset"))
            ok = ok and rec["ok"]
        report["matrix_seconds"] = round(time.time() - t, 1)
        report["pictures_identical_across_routes"] = pictures_identical(list(report["matrix"].values()))

    if ok and a.engines and a.concurrent:
        # A distinct bundle: the box the workspace always has, as another asset.
        (ws / "programs" / "other.gw.py").write_text(
            "from greenware import Asset, box\n\ndef build(p):\n    a = Asset('other')\n"
            "    a.material('paint', base_color=(0.8, 0.2, 0.2), roughness=0.6)\n"
            "    a.part(box(0.3, 0.2, 0.1), group='body', material='paint')\n    return a\n", encoding="utf-8")
        b_other = cli(ws, "build", "--program", "programs/other.gw.py", "--out", "out_other")
        report["distinct_generations"] = b_other.get("bundle_generation") != b_sdk["bundle_generation"]
        ok = ok and not b_other.get("error") and report["distinct_generations"]
        want = {b_sdk["bundle"]: (b_sdk["bundle_generation"], b_sdk.get("asset")),
                b_other.get("bundle"): (b_other.get("bundle_generation"), b_other.get("asset"))}
        groups = {}
        for route in a.overlap_routes:
            specs = [(f"concurrent.{route}.same_a", route, b_sdk["bundle"]),
                     (f"concurrent.{route}.same_b", route, b_sdk["bundle"]),
                     (f"concurrent.{route}.other", route, b_other.get("bundle"))]
            t = time.time()
            recs = overlapping(specs, a.engines, ws=ws, keep=keep, t0=t0, issue=issue)
            files_from(recs)
            for rec in recs:
                judge(rec, *want[rec["bundle"]])
                ok = ok and rec["ok"]
            groups[route] = {"seconds": round(time.time() - t, 1), "requests": {r["label"]: r for r in recs},
                             "overlaps": overlaps(recs), "work_overlaps": overlaps(recs, "work"),
                             "pictures_present": pictures_present(recs),
                             "same_bundle_pictures_identical": pictures_identical(recs[:2])}
        report["concurrent"] = groups

    report["ok"] = ok
    report["finished_at"] = now(t0)[0]
    (keep / "replay.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"ok": ok, "identities_equal": same, "commit": report["run"]["commit"],
                      "matrix": {r: {e: v["ok"] for e, v in m["engines"].items()} for r, m in report["matrix"].items()},
                      "concurrent": {k: {e: v["ok"] for e, v in m["engines"].items()}
                                     for g in report.get("concurrent", {}).values()
                                     for k, m in g["requests"].items()},
                      "pictures_present": {k: v for g in report.get("concurrent", {}).values()
                                           for k, v in g["pictures_present"].items()}}, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
