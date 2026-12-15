"""One small reproducible authoring task, shared by the client adapters and the reference agent."""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path

BRIEF = ("Using only Greenware MCP tools, build programs/bench.gw.py with width 1.8 and paint #20458b. "
         "Measure out/bench and check it. Report its width in metres and whether you received its sheet.")
STEPS = (
    ("build", {"program": "programs/bench.gw.py", "params": {"width": 1.8, "paint": "#20458b"}}),
    ("measure", {"bundle": "out/bench"}),
    ("check", {"bundle": "out/bench"}),
)
PROBE = ("Ask Greenware discover for api:asset.", (("discover", {"ids": ["api:asset"]}),))
PROGRAM = Path(__file__).resolve().parents[2] / "examples/trailstop/bench.gw.py"


def image_hashes(obj):
    """Recognize image *parts*. Plain strings (including serialized images) do not count."""
    if isinstance(obj, list):
        for item in obj:
            yield from image_hashes(item)
    elif isinstance(obj, dict):
        kind = obj.get("type")
        if kind in ("input_image", "image_url", "image"):
            url = obj.get("image_url")
            if isinstance(url, dict):
                url = url.get("url")
            if isinstance(url, str) and url.startswith("data:image/") and ";base64," in url:
                yield sha256(base64.b64decode(url.split(",", 1)[1], validate=True)).hexdigest()
            source = obj.get("source", {})
            if isinstance(source, dict) and source.get("type") == "base64":
                yield sha256(base64.b64decode(source["data"], validate=True)).hexdigest()
        elif kind == "function_call_output":
            yield from image_hashes(obj.get("output"))
        elif kind == "tool_result" or obj.get("role") in ("user", "tool"):
            yield from image_hashes(obj.get("content"))


def offered(tools):
    for tool in tools:
        name = tool.get("function", tool).get("name")
        if isinstance(name, str) and tool.get("type") != "namespace":
            yield name
        if tool.get("type") == "namespace":
            for nested in offered(tool["tools"]):
                yield name + "." + nested


@dataclass
class Trial:
    client: str
    workspace: Path
    probe: bool = False
    model: str = "local fixed calls"
    boundary: str = "local model request"
    tools: set[str] = field(default_factory=set)
    requests: int = 0
    startup_reads: int = 0
    calls: list[str] = field(default_factory=list)
    images: set[str] = field(default_factory=set)
    returned: set[str] = field(default_factory=set)
    generations: dict[str, str] = field(default_factory=dict)
    issue: str = ""

    @property
    def brief(self):
        return PROBE[0] if self.probe else BRIEF

    @property
    def steps(self):
        return PROBE[1] if self.probe else STEPS

    def observe(self, names, images):
        self.requests += 1
        self.tools.update(names)
        self.images.update(images)

    def next_call(self):
        if self.issue or len(self.calls) >= len(self.steps):
            return None
        op, args = self.steps[len(self.calls)]
        choices = [name for name in (op, "greenware_" + op, "mcp__greenware__" + op, "mcp__greenware." + op)
                   if name in self.tools]
        if not choices:
            self.issue = f"Greenware {op} was not offered"
            return None
        self.calls.append(op)
        return choices[0], args

    def report(self):
        sheet = self.workspace / "out/bench/sheet.png"
        digest = sha256(sheet.read_bytes()).hexdigest() if sheet.is_file() else None
        glb = self.workspace / "out/bench/bench.glb"
        delivered = bool(digest and digest in self.images)
        errors = [self.issue] if self.issue else []
        if self.calls != [op for op, _ in self.steps] or not set(self.calls) <= self.returned:
            errors.append("incomplete tool results")
        glb_sha256 = None
        if not self.probe:
            if not delivered:
                errors.append(f"exact sheet missing at {self.boundary}")
            if not glb.is_file():
                errors.append("no bench GLB")
            else:
                # Read back the published dimensions independently of the model response.
                try:
                    import greenware
                    facts = greenware.measure(str(glb.parent)).model_dump(mode="json")
                    xyz = facts["levels"][0]["bounds_m"]
                    if abs(xyz["max"][0] - xyz["min"][0] - 1.8) > .00001:
                        errors.append("wrong width")
                    recipe = json.loads((glb.parent / "bench.recipe.json").read_bytes())
                    if recipe.get("params") != STEPS[0][1]["params"]:
                        errors.append("wrong saved parameters")
                    if any(self.generations.get(op) != facts["bundle_generation"] for op, _ in self.steps):
                        errors.append("missing or inconsistent bundle generation")
                    glb_sha256 = sha256(glb.read_bytes()).hexdigest()
                except Exception as exc:
                    errors.append(f"unreadable bundle ({type(exc).__name__})")
        return dict(client=self.client, model=self.model, boundary=self.boundary, requests=self.requests,
                    tools=sorted(self.tools), generations=self.generations,
                    startup_reads=self.startup_reads,
                    calls=self.calls, returned=sorted(self.returned), exact_sheet=delivered if not self.probe else None,
                    images=len(self.images), sheet_sha256=digest,
                    glb_sha256=glb_sha256, errors=errors)


def _matches(name, raw):
    if name == "discover":
        entries = raw.get("entries")
        return isinstance(entries, list) and any(
            isinstance(entry, dict) and entry.get("id") == "api:asset" for entry in entries)
    if raw.get("asset") != "bench" or not raw.get("bundle_generation"):
        return False
    if name == "check":
        return (raw.get("ok") is True and raw.get("integrity") == "match" and raw.get("recorded")
                and raw.get("recorded") == raw.get("files") == raw.get("rebuilt"))
    if name == "build":
        return raw.get("bundle") and raw.get("recipe_id") and raw.get("measures")
    return name == "measure" and raw.get("levels") and raw.get("targets") and "measures" not in raw


def record_result(trial, name, items):
    """Count a result only after the corresponding operation's JSON arrives at the model."""
    if isinstance(items, str):
        items = [items]
    for item in items:
        raw = item["text"] if isinstance(item, dict) and item.get("type") in ("text", "input_text") else item
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                continue
        if not isinstance(raw, dict):
            continue
        if raw.get("error") or raw.get("ok") is False:
            trial.issue = f"{name} returned a refusal"
            return
        if _matches(name, raw):
            trial.returned.add(name)
            if name != "discover":
                trial.generations[name] = raw["bundle_generation"]
            return
