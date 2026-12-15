"""A collection stores the exact reviewed generation. An old name never selects a newer build."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import greenware
from greenware.bundle.read import read_bundle
from greenware.bundle.write import write_bundle
from greenware.ops.build import build_bundle
from greenware.ops.mcp import server
from helpers.three_ways import sdk


def finished(width=.4, name="box"):
    _, _, built = build_bundle(f"programs/{name}.gw.py", {"width": width} if name == "box" else {})
    path = Path("out", name)
    write_bundle(built, path)
    return {"bundle": path.as_posix(), "generation": built["generation"], "authors": ["Workshop", "Rae"],
            "model": "test", "harness": "test-runner", "licence": "CC0-1.0", "note": "Checked dimensions"}


def tree(root):
    root = Path(root)
    return {f.relative_to(root).as_posix(): f.read_bytes() for f in root.rglob("*") if f.is_file()}


def test_two_revisions_restore_the_original_bytes_including_program_and_metadata(workspace):
    jobs = []
    for width in (.41, .78):
        args = finished(width)
        files = tree("out/box")
        Path("out/box/notes.txt").write_text("belongs to the project")
        saved = greenware.save(**args)
        assert saved.output_id == read_bundle(args["bundle"]).sidecar["output_id"]
        assert saved.licence == "CC0-1.0" and saved.authors == args["authors"]
        assert saved.model == "test" and saved.harness == "test-runner"
        assert saved.revision == greenware.save(**args).revision
        assert tree("out/box") == {**files, "notes.txt": b"belongs to the project"}
        jobs.append((files, saved))
        Path("out/box/notes.txt").unlink()
    assert jobs[0][1].revision != jobs[1][1].revision
    for i, (files, saved) in enumerate(jobs):
        result = greenware.fetch(revision=saved.revision, out=f"restored/{i}")
        assert tree(result.bundle) == files
        assert read_bundle(result.bundle).generation == saved.bundle_generation
        assert result.note == saved.note and result.authors == saved.authors
        assert not Path(result.bundle, "notes.txt").exists()
        assert sdk("fetch", revision=saved.revision, out=result.bundle)["error"]["code"] == "DESTINATION_EXISTS"
        assert tree(result.bundle) == files


def test_a_concurrent_identical_save_converges_and_a_stale_review_is_refused(workspace):
    args = finished()
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda _: greenware.save(**args), range(6)))
    assert len({result.revision for result in results}) == 1
    assert len(list(Path(".greenware/collection").rglob("review.json"))) == 1
    other = greenware.save(**{**args, "note": "Second review"})
    assert other.revision != results[0].revision
    finished(.72)
    assert sdk("save", **args)["error"]["code"] == "REVIEW_CHANGED"


def test_collisions_incomplete_entries_and_changed_files_cannot_hide_under_the_same_id(workspace):
    args = finished()
    saved = greenware.save(**args)
    entry, = Path(".greenware/collection").rglob("review.json")
    original = entry.read_bytes()
    entry.write_bytes(b"{}")
    for response in (sdk("save", **args), sdk("fetch", revision=saved.revision, out="copy")):
        assert "error" in response
    assert entry.read_bytes() == b"{}" and not Path("copy").exists()
    entry.write_bytes(original)
    glb, = entry.parent.rglob("box.glb")
    glb.write_bytes(b"changed")
    assert "error" in sdk("fetch", revision=saved.revision, out="copy")
    assert "error" in sdk("save", **args) and glb.read_bytes() == b"changed"
    entry.unlink()
    assert "error" in sdk("save", **args)
    assert not entry.exists() and not Path("copy").exists()


def test_failed_publication_is_retryable_and_paths_do_not_escape(workspace, monkeypatch):
    import greenware.ops.library as library

    args = finished()
    assert "error" in sdk("save", collection="out/box/inside", **args)
    for word in ("..", "fake", "a/" * 32):
        assert "error" in sdk("fetch", revision=word, out="restored")
    with monkeypatch.context() as patch:
        def full(*args):
            raise OSError("full")
        patch.setattr(library, "_commit", full)
        assert "error" in sdk("save", **args)
    assert not list(Path(".greenware/collection").rglob("review.json"))
    saved = greenware.save(**args)
    assert "error" in sdk("fetch", revision=saved.revision, out=".greenware/collection/tmp")
    assert greenware.fetch(revision=saved.revision, out="restored").revision == saved.revision


def test_no_destination_lock_while_reading_and_no_copy_over_a_stale_journal(workspace, monkeypatch):
    import contextlib
    import numpy as np
    import greenware.ops.library as library

    args = finished()
    saved = greenware.save(**{**args, "authors": np.array(["Nia", "Eli"])})
    assert saved.authors == ["Nia", "Eli"]
    journal = Path(".recovered.greenware-publish")
    journal.mkdir()
    (journal / "previous.json").write_bytes(b"private")
    flags = []
    original = library._stored

    @contextlib.contextmanager
    def reading(*args):
        with original(*args) as result:
            flags.append("reading")
            yield result
            flags.pop()

    destination = library.bundle_session

    def writing(*args, **kwargs):
        assert not flags
        return destination(*args, **kwargs)

    monkeypatch.setattr(library, "_stored", reading)
    monkeypatch.setattr(library, "bundle_session", writing)
    result = sdk("fetch", revision=saved.revision, out="recovered")
    assert result["error"]["code"] == "BUNDLE_RECOVERY_REQUIRED"
    assert not Path("recovered").exists() and (journal / "previous.json").read_bytes() == b"private"
    assert greenware.fetch(revision=saved.revision, out="available").revision == saved.revision


def test_the_original_format_checks_apply_and_missing_credit_is_never_invented(workspace):
    args = finished()
    saved = greenware.save(args["bundle"], args["generation"])
    assert saved.licence == "NOASSERTION" and saved.authors == []
    assert not saved.harness and not saved.model
    path = Path(args["bundle"]) / "box.parts.json"
    record = json.loads(path.read_bytes())
    record["greenware"] = "parts-1"
    path.write_text(json.dumps(record))
    index = path.with_name("box.files.json")
    data = json.loads(index.read_bytes())
    data["files"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    index.write_text(json.dumps(data))
    result = sdk("save", **args)
    assert result["error"]["code"] == "BAD_BUNDLE"


def cli(name, **kwargs):
    command = [sys.executable, "-m", "greenware", name, "--json"]
    for key, value in kwargs.items():
        if isinstance(value, bool):
            command.append("--" + ("" if value else "no-") + key)
            continue
        command.extend(["--" + key, *(value if isinstance(value, list) else [value])])
    result = subprocess.run(command, capture_output=True, encoding="utf8", timeout=90)
    assert result.returncode == 0, (result.stderr, result.stdout)
    return json.loads(result.stdout)


def test_sdk_cli_and_opt_in_mcp_save_and_fetch_agree(workspace):
    from fastmcp import Client

    async def compare():
        args = finished()
        expected = sdk("save", **args)
        assert cli("save", **args) == expected
        async with Client(server()) as client:
            assert "save" not in {tool.name for tool in await client.list_tools()}
        async with Client(server(collection=True)) as client:
            assert {"save", "fetch"} <= {tool.name for tool in await client.list_tools()}
            got = await client.call_tool("save", args)
            assert json.loads(got.content[0].text) == expected
            key = expected["revision"]
            got = await client.call_tool("fetch", {"revision": key, "out": "via-mcp"})
            from_mcp = json.loads(got.content[0].text)
            from_cli = cli("fetch", revision=key, out="via-cli")
            from_sdk = sdk("fetch", revision=key, out="via-sdk")
            assert from_mcp == {**from_cli, "bundle": "via-mcp"} == {**from_sdk, "bundle": "via-mcp"}
            assert tree("via-mcp") == tree("via-cli") == tree("via-sdk") == tree("out/box")
    asyncio.run(compare())
