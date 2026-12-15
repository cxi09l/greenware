"""Run the local s&box importer smoke check in a new, disposable Windows project."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from .measure import OVERRIDE, PLACEMENT, check_placement, check_revision, measure

ROOT = Path(__file__).resolve().parents[2]
SCENE = "scenes/minimal.scene"


def check_project(meta, project):
    if (meta.get("kind") != "editor" or not meta.get("pid") or not meta.get("project")
            or Path(meta["project"]).resolve() != project.resolve()):
        raise ValueError("sbox-cli did not open the disposable project")


class Client:
    """One line of UTF-8 JSON per message. The CLI owns the startup and request timeouts."""

    def __init__(self, writer, reader):
        self.input, self.output = writer, reader
        self.seq = 0
        self.schemas = {}

    def rpc(self, method, params=None, *, notify=False):
        message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notify:
            self.seq += 1
            message["id"] = self.seq
        self.input.write(json.dumps(message) + "\n")
        self.input.flush()
        if notify:
            return
        for line in self.output:
            reply = json.loads(line)
            if "error" in reply and reply.get("id") in (None, self.seq):
                raise RuntimeError(f"{method} failed: {reply['error']}")
            if reply.get("id") == self.seq:
                return reply["result"]
        raise RuntimeError(f"sbox-cli disconnected during {method}. Inspect the CLI log")

    def call(self, name, /, **arguments):
        if self.schemas:
            schema = self.schemas.get(name)
            if schema is None or arguments.keys() - schema.get("properties", {}).keys() or (
                    set(schema.get("required", [])) - arguments.keys()):
                raise RuntimeError(f"Unexpected s&box tool or arguments for {name}: {schema}")
        reply = self.rpc("tools/call", {"name": name, "arguments": arguments})
        text = "\n".join(item["text"] for item in reply.get("content", []) if item["type"] == "text")
        if reply.get("isError"):
            raise RuntimeError(f"{name} failed: {text}")
        if "structuredContent" in reply:
            return reply["structuredContent"]
        try:
            return json.loads(text)
        except ValueError:
            return text

    def orient(self, project):
        hello = self.rpc("initialize", {
            "protocolVersion": "2025-11-25", "capabilities": {},
            "clientInfo": {"name": "greenware-smoke", "version": "1"},
        })
        meta = hello["_meta"]
        check_project(meta, project)
        self.rpc("notifications/initialized", notify=True)
        self.schemas = {t["name"]: t["inputSchema"] for t in self.rpc("tools/list")["tools"]}
        deadline = time.monotonic() + 90
        while True:
            status = fields(self.call("editor_status"))
            if not status["iscompiling"]:
                break
            if time.monotonic() > deadline:
                raise RuntimeError("Timed out waiting for editor compilation")
            time.sleep(.5)
        if status["isplaying"] or status["scenehasunsavedchanges"]:
            raise RuntimeError("The new project is playing or has unsaved changes")
        if status.get("lastcompilesucceeded") is False or status["lastcompileerrors"]:
            raise RuntimeError("The editor reported a failed project build")
        self.schemas.update({t["name"]: t["inputSchema"] for t in self.call("search_tools")["tools"]})
        return {"pid": meta["pid"], "engine": status["engineversion"],
                "last_compile_succeeded": status.get("lastcompilesucceeded")}


def fields(result):
    # Some built-in result classes use PascalCase, others use camelCase.
    return {k.lower(): v for k, v in result.items()}


@contextmanager
def editor(cli, project, log):
    with log.open("wb") as errors:
        # On a new engine build the editor indexes the asset library, compiles
        # shaders and builds editor packages before opening its MCP endpoint.
        process = subprocess.Popen(
            [cli, "--project", project, "--startup-timeout", "480", "--request-timeout", "120"],
            cwd=project.parent, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors,
            encoding="utf-8",
        )
        try:
            yield Client(process.stdin, process.stdout)
        finally:
            # EOF asks the CLI to close only the editor it launched for this project.
            process.stdin.close()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise RuntimeError("sbox-cli did not close after disconnect") from None
            finally:
                process.stdout.close()
        if process.returncode:
            raise RuntimeError(f"sbox-cli exited with {process.returncode}. Inspect {log.name}")


def command(*args):
    run = subprocess.run(args, cwd=ROOT, capture_output=True, encoding="utf-8", timeout=120)
    if run.returncode:
        raise RuntimeError(run.stderr.strip() or run.stdout.strip() or f"Command failed ({run.returncode})")
    return run.stdout.strip()


def write(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def reject_revision(source, assets, stage):
    """Corrupt a private copy only. The project must still hold the original source bytes."""
    from greenware.bundle.read import open_bundle
    from greenware.bundle.storage import file_inventory, relative_file
    from greenware.errors import GreenwareError
    from greenware.ops.sbox import export

    def hashes():
        return {p.relative_to(assets).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in (assets / "models/greenware").rglob("*") if p.is_file()}

    before = hashes()
    if not before:
        raise ValueError("No staged s&box sources to protect")
    bad = stage / "bad-input"
    bad.mkdir()
    with open_bundle(source, runtime=True) as original:
        name = original.asset + ".files.json"
        listed, _ = file_inventory(original.path, name, original.asset)
        for member in [*listed, name]:
            dest = relative_file(bad, member)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(relative_file(original.path, member).read_bytes())
        relative_file(bad, original.sidecar["levels"][0]["file"]).write_bytes(b"broken")
    try:
        export(bad, assets)
    except GreenwareError as exc:
        if exc.code != "BAD_BUNDLE" or hashes() != before:
            raise ValueError("The refusal or retained sources did not match") from exc
        return {"refused": exc.code, "unchanged_files": len(before)}
    raise ValueError("A broken revision was accepted")


def inspect(cli, project, source, stage, first, *, recovering=False):
    from greenware.bundle.read import read_bundle

    assets = project.parent / "Assets"
    bundle = read_bundle(source, runtime=True)
    if first and not recovering and (first["asset"] != bundle.asset or first["bundle_generation"] == bundle.generation):
        raise ValueError("Use two different generations of the same asset")
    if not recovering:
        command(sys.executable, "-m", "greenware", "importers", "--sbox", source, "--out", assets, "--json")
    [manifest] = assets.glob("models/greenware/*/greenware.sbox.json")
    plan = json.loads(manifest.read_text(encoding="utf-8"))
    write(stage / "source.json", plan)
    if plan["bundle_generation"] != bundle.generation:
        raise ValueError("The source changed while staging it")
    if first and plan["model"] != first["model"]:
        raise ValueError("Use two revisions of the same asset")

    with editor(cli, project, stage / "cli.log") as client:
        info = client.orient(project)
        write(stage / "editor.json", info)
        if first and first["pid"] == info["pid"]:
            raise ValueError("The original editor is still open")
        for path in [*plan["levels"][0]["materials"].values(), plan["model"]]:
            result = fields(client.call("asset_compile", path=path, full=True))
            if not result["success"] or result["path"] != path:
                errors = client.call("read_console", minimumLevel="Warn", filter=Path(path).stem, limit=20)
                raise RuntimeError(f"Could not compile {path}: {errors}")
        active = fields(client.call("open_scene", path=SCENE))
        if active["activepath"] != SCENE:
            raise RuntimeError("The minimal scene did not open")
        if first is None:
            placement = {k: ",".join(map(str, v)) for k, v in PLACEMENT.items()}
            placed = fields(client.call("spawn_model", name="Greenware proof", model=plan["model"],
                                        material=OVERRIDE, **placement))
            saved = fields(client.call("save_scene"))
            if saved["saved"] != SCENE or saved["hasunsavedchanges"]:
                raise RuntimeError("The placement was not saved in the disposable scene")
        native = client.call("run_csharp", path=str(Path(__file__).resolve().with_name("readback.csx")))
        write(stage / "native.json", native)
        if first is None and placed["id"] != native["id"]:
            raise ValueError("The readback did not match the object just placed")
        return {**info, **measure(bundle, plan, native), "asset": bundle.asset, "skipped": plan["skipped"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--revision", type=Path, help="same asset, new generation with changed dimensions")
    parser.add_argument("--cli", type=Path, help="path to sbox-cli.exe (default uses FACEPUNCH_ENGINE)")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("sbox-cli --project requires Windows")
    cli = args.cli or Path(os.environ.get("FACEPUNCH_ENGINE", "")) / "bin/managed/sbox-cli.exe"
    if not cli.is_file():
        parser.error("Set FACEPUNCH_ENGINE or supply --cli pointing to the installed sbox-cli.exe")
    cli = cli.resolve()
    out = ROOT / "out/sbox"
    out.mkdir(exist_ok=True, parents=True)
    run = Path(tempfile.mkdtemp(prefix="editor-", dir=out))
    receipt = {"passed": False, "stage": "project", "scene": SCENE}
    print(run / "receipt.json", flush=True)
    try:
        title = "gw" + run.name.removeprefix("editor-").replace("_", "x")
        project = Path(command(cli, "--new", title, "--template", "game.minimal", "--in", run)).resolve()
        if project != run / title / f"{title}.sbproj" or not project.is_file():
            raise ValueError("Unexpected project path from sbox-cli")
        for key, source in [("original", args.bundle), ("recovery", args.bundle if args.revision else None),
                            ("revision", args.revision)]:
            if source is None:
                continue
            receipt["stage"] = key
            (run / key).mkdir()
            write(run / "receipt.json", receipt)
            if key == "recovery":
                receipt["bad_input"] = reject_revision(source.resolve(), project.parent / "Assets", run / key)
            receipt[key] = inspect(cli, project, source.resolve(), run / key, receipt.get("original"),
                                   recovering=key == "recovery")
            if key == "recovery":
                check_placement(receipt["original"], receipt["recovery"])
                if receipt["original"]["bundle_generation"] != receipt["recovery"]["bundle_generation"]:
                    raise ValueError("Recovery loaded another generation")
        if args.revision:
            check_revision(receipt["original"], receipt["revision"])
        receipt.update(passed=True, stage="complete")
    except Exception as exc:
        receipt["error"] = str(exc)
        raise
    finally:
        write(run / "receipt.json", receipt)


if __name__ == "__main__":
    main()
