"""A file path in prose, an image rewritten as text or a stale sheet cannot prove image delivery."""
import base64
from hashlib import sha256
import json

import pytest

from scripts.comparison.brief import Trial, image_hashes, offered, record_result
from scripts.comparison.clients import isolated
from scripts.comparison.wire import _reply, observe


@pytest.mark.parametrize("kind", ["anthropic", "responses", "chat"])
def test_model_inputs_count_only_typed_image_parts(kind):
    data = b"new sheet"
    encoded = base64.b64encode(data).decode()
    url = "data:image/png;base64," + encoded
    image = {
        "anthropic": {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": encoded}},
        "responses": {"type": "input_image", "image_url": url},
        "chat": {"type": "image_url", "image_url": {"url": url}},
    }[kind]
    assert list(image_hashes([{"role": "user", "content": [image]}])) == [sha256(data).hexdigest()]
    assert list(image_hashes([{"type": "function_call_output", "output": [image]}])) == [sha256(data).hexdigest()]
    assert list(image_hashes([{"type": "tool_result", "content": [image]}])) == [sha256(data).hexdigest()]
    assert list(image_hashes([{"role": "tool", "metadata": {"image": image}}])) == []
    assert list(image_hashes([{"type": "text", "text": json.dumps(image)}, url, "sheet.png"])) == []


def test_missing_sheet_or_partial_reply_fails_even_after_successful_exit(tmp_path):
    trial = Trial("codex", tmp_path)
    sheet = tmp_path / "out/bench/sheet.png"
    sheet.parent.mkdir(parents=True)
    sheet.write_bytes(b"new")
    trial.observe(["build", "measure", "check"], [sha256(b"old").hexdigest()])
    for name, _ in trial.steps:
        assert trial.next_call()[0] == name
    record_result(trial, "build", [dict(asset="bench", bundle_generation="g", bundle="out/bench",
                                        recipe_id="abc", measures={"asset": "bench"})])
    record_result(trial, "check", [dict(asset="bench", bundle_generation="g", ok=True, integrity="match",
                                        recorded="abc", files="abc", rebuilt="abc")])
    row = trial.report()
    assert row["errors"] == ["incomplete tool results", "exact sheet missing at local model request", "no bench GLB"]
    assert row["returned"] == ["build", "check"]


def test_namespace_and_separate_startup_reads(tmp_path):
    names = list(offered([dict(type="namespace", name="mcp__greenware", tools=[dict(name="discover")])]))
    assert names == ["mcp__greenware.discover"]
    trial = Trial("opencode", tmp_path, True)
    trial.startup_reads = 1
    trial.observe(["read", "greenware_discover"], [])
    assert trial.next_call() == ("greenware_discover", {"ids": ["api:asset"]})
    observe(trial, {"messages": [
        {"role": "tool", "tool_call_id": "call_gw1", "content": "AGENTS.md"},
        {"role": "tool", "tool_call_id": "call_gw2", "content": '{"entries":[{"id":"api:asset"}]}'},
    ]})
    assert not trial.report()["errors"] and trial.report()["exact_sheet"] is None


def test_wrong_or_empty_replies_and_a_partial_bundle_cannot_pass(tmp_path):
    trial = Trial("python-mcp", tmp_path)
    record_result(trial, "discover", [{'matches': [], 'entries': []}])
    record_result(trial, "check", [dict(asset="bench", bundle_generation="g", ok=None)])
    record_result(trial, "measure", [dict(asset="bench", bundle_generation="g", levels=[1], measures={"n": 1})])
    assert not trial.returned
    file = tmp_path / "out/bench/bench.glb"
    file.parent.mkdir(parents=True)
    file.write_bytes(b"truncated")
    assert any("unreadable bundle" in problem for problem in trial.report()["errors"])


def test_local_profiles_do_not_inherit_credentials_or_shared_config(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-value")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-value")
    monkeypatch.setenv("OPENCODE_CONFIG", "project")
    env = isolated(tmp_path)
    assert not {"OPENAI_API_KEY", "ANTHROPIC_API_KEY", "OPENCODE_CONFIG"}.intersection(env)
    assert all(str(tmp_path) in env[key] for key in ("CODEX_HOME", "USERPROFILE", "HOME", "XDG_CONFIG_HOME"))


@pytest.mark.parametrize("protocol", ["responses", "messages", "completions"])
def test_local_model_stream_and_object_use_same_fixed_call(protocol):
    step = ("greenware_build", {"program": "programs/bench.gw.py"})
    for stream in (True, False):
        content_type, body = _reply(protocol, step, 1, {"model": "fixture", "stream": stream})
        assert ("event-stream" in content_type) == stream
        assert all(token in body for token in ("greenware_build", "programs/bench.gw.py", "call_gw1"))
