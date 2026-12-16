"""Exercise a wheel outside its checkout in a new working directory."""
import argparse
import asyncio
import json
import os
import platform
import shutil
import subprocess
import sys
from importlib import metadata, util
from pathlib import Path

from PIL import Image, ImageChops

FIXTURE = Path(__file__).resolve().parent / "fixtures/housing.gw.py"


def call(*args):
    result = subprocess.run([sys.executable, "-P", "-m", "greenware", *args, "--json"],
                            stdout=subprocess.PIPE, timeout=180)
    if result.returncode:
        raise RuntimeError(result.stdout.decode("utf8", "replace")[:800])
    return json.loads(result.stdout)


async def check_mcp(gw, bundle):
    from fastmcp import Client

    config = json.loads(Path(".mcp.json").read_bytes())
    async with Client(config) as client:
        for op, inputs in (("discover", {"ids": ["kind:loft"], "brief": True}),
                           ("measure", {"bundle": bundle, "brief": True})):
            expected = getattr(gw, op)(**inputs).model_dump(mode="json")
            response = await client.call_tool(op, inputs)
            if json.loads(response.content[0].text) != expected:
                raise ValueError(f"{op} differs between MCP and Python")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=False)
    os.chdir(args.directory)
    os.environ["GREENWARE_BUILT_LIST"] = str(Path("state/built.txt").absolute())
    import greenware as gw

    distribution = metadata.distribution("greenware")
    if distribution.version != gw.__version__:
        raise ValueError("the distribution and import versions differ")
    health = call("doctor", "--smoke")
    if not health["ok"] or not health["smoke"]["verified"]:
        raise ValueError("failed the sandbox build")
    call("init", "--path", "studio", "--harness", "claude-code")
    os.chdir("studio")
    program = "programs/housing.gw.py"
    shutil.copyfile(FIXTURE, program)
    first = call("build", "--program", program)
    bundle = first["bundle"]
    Path("views.json").write_text('[{"at":"face","from":"front","fit":true}]', encoding="utf8")
    view = call("picture", "--bundle", bundle, "--views", "@views.json", "--name", "dial")
    shutil.copyfile(view["pictures"][0], "first.png")
    shutil.copyfile(Path(bundle, "pictures/dial.cameras.json"), "saved.json")
    revised = gw.edit(program=program, base=first["source"],
                      replacements=[{"old": '"angle": 15.0', "new": '"angle": 70.0'}])
    replay = call("picture", "--bundle", bundle, "--cameras", "saved.json", "--no-follow", "--name", "dial")
    if replay["bundle_generation"] != revised.bundle_generation or revised.bundle_generation == first["bundle_generation"]:
        raise ValueError("unexpected bundle generation")
    with Image.open("first.png") as before, Image.open(replay["pictures"][0]) as after:
        if before.size != after.size:
            raise ValueError("camera replay changed size")
        width, height = before.size
        centre = (width // 4, height // 5, 3 * width // 4, 3 * height // 5)
        delta = ImageChops.difference(before.convert("RGB"), after.convert("RGB"))
        if not delta.crop(centre).getbbox():
            raise ValueError("expected a visible needle change")
    history = gw.source(program=bundle, history=True).history
    if [row["source"] for row in history] != [first["source"], revised.source]:
        raise ValueError("history must keep both source IDs in order")
    if not call("check", "--bundle", bundle)["ok"]:
        raise ValueError("revision did not verify")
    asyncio.run(check_mcp(gw, bundle))
    wheel = distribution.read_text("WHEEL") or ""
    print(json.dumps(dict(os=platform.system(), release=platform.release(), arch=platform.machine(),
                          python=platform.python_version(), version=gw.__version__,
                          tags=[s[5:] for s in wheel.splitlines() if s.startswith("Tag: ")],
                          native=util.find_spec("greenware._native_core") is not None,
                          readers_detected=health["engines"], backend=first["device"]["backend"],
                          revisions=len(history), mcp=True, preview_changed=True)))


if __name__ == "__main__":
    main()
