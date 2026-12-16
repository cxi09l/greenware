"""Profile a fresh workspace. Run under scripts/one_at_a_time.py with a new output path."""
import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from time import perf_counter

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def record(event, **fields):
    with Path("results.jsonl").open("a", encoding="utf8") as log:
        print(json.dumps(dict(event=event, **fields), sort_keys=True), file=log, flush=True)


def timed(call, *args, **kwargs):
    start = perf_counter()
    result = call(*args, **kwargs)
    return round(perf_counter() - start, 6), result


def cli(*args):
    process = subprocess.run([sys.executable, "-m", "greenware", *args, "--json"],
                             stdout=subprocess.PIPE, timeout=180)
    if process.returncode:
        raise RuntimeError(process.stdout.decode("utf8", "replace")[:800])
    return json.loads(process.stdout)


def size_report(gw, folder):
    sizes = {}
    for name, options in (("full", {"detail": "full"}), ("summary", {}), ("brief", {"brief": True})):
        sizes[name] = len(gw.measure(bundle=folder, **options).model_dump_json().encode("utf8"))
    record("bytes", **sizes)


def pixel_hash(path):
    from PIL import Image

    with Image.open(path) as img:
        return digest(str(img.size).encode() + img.convert("RGBA").tobytes())


def profiles(gw, name, repeats):
    from greenware.bundle.read import open_bundle
    from greenware.measure.surface import read_surfaces, self_crossings

    program = f"programs/{name}.gw.py"
    params = {"ticks": 120} if name == "housing" else {}
    folder = f"out/{name}"
    Path("settings.json").write_text(json.dumps(params), encoding="utf8")
    for i in range(repeats):
        # Alternate order to reduce first-run bias. The operating system file cache is shared.
        for mode in (("cli", "sdk") if i % 2 == 0 else ("sdk", "cli")):
            if mode == "cli":
                elapsed, result = timed(cli, "build", "--program", program, "--params", "@settings.json",
                                        "--out", "out")
            else:
                elapsed, built = timed(gw.build, program=program, params=params)
                result = built.model_dump()
            glb = digest(Path(folder, name + ".glb").read_bytes())
            record("build", mode=mode, trial=i, wall=elapsed, stages=result["timing_s"],
                   glb=glb, device=result["device"], triangles=result["levels"][0]["triangles"])
            if i == 0 and mode == "cli":
                expected = glb
            if glb != expected:
                raise ValueError("different geometry or materials")
        elapsed, check = timed(gw.check, bundle=folder)
        if not check.ok:
            raise ValueError("rebuild check failed")
        # A separate probe of all emitted surfaces, not an additive build stage.
        with open_bundle(folder) as bundle:
            surfaces, _ = read_surfaces(bundle, 0)
            seconds, hits = timed(lambda: [self_crossings(s) for s in surfaces.values()])
        record("verify", trial=i, validation=elapsed, crossing_probe=seconds,
               crossings=sum(bool(h and h.get("checked")) for h in hits),
               unchecked=sum(bool(h and not h.get("checked")) for h in hits))
    size_report(gw, folder)
    previews(gw, folder, program, params, repeats)


def previews(gw, folder, program, params, repeats):
    # File digest comparisons use decoded RGBA. Names stay fixed across camera replays.
    hashes = {}
    for i in range(repeats):
        for mode in (("cli", "sdk") if i % 2 == 0 else ("sdk", "cli")):
            if mode == "cli":
                wall, result = timed(cli, "picture", "--bundle", folder, "--kind", "orbit", "--name", "inspect")
                file = result["pictures"][0]
            else:
                wall, result = timed(gw.picture, bundle=folder, kind="orbit", name="inspect")
                file = result.pictures[0]
            pixels = pixel_hash(file)
            record("preview", mode=mode, trial=i, wall=wall, pixels=pixels)
            if hashes.setdefault("original", pixels) != pixels:
                raise ValueError("same view differs")
    source = Path(program).read_text(encoding="utf8")
    paint = "0.9, 0.41, 0.13" if "cuff" in program else "0.03, 0.21, 0.23"
    changed = source.replace(paint, "0.56, 0.08, 0.12")
    geometry = {"wall": 0.007} if "cuff" in program else {"angle": 90}
    for variant, code, options, kind in (
        ("camera", source, params, "sides"),
        ("shape", source, {**params, **geometry}, "orbit"),
        ("paint", changed, params, "orbit"),
        ("restore", source, params, "orbit"),
    ):
        Path(program).write_text(code, encoding="utf8")
        if variant != "camera":
            gw.build(program=program, params=options)
        shown = gw.picture(bundle=folder, kind=kind, name="inspect")
        pixels = pixel_hash(shown.pictures[0])
        record("replay", variant=variant, pixels=pixels)
        if (pixels == hashes["original"]) != (variant == "restore"):
            raise ValueError("unexpected preview after " + variant)


def inventory(folder):
    return {str(p.relative_to(folder)): digest(p.read_bytes()) for p in Path(folder).rglob("*.glb")}


def changes(gw, name):
    child = Path("programs/housing.gw.py")
    program = "programs/display.scene.gw.py" if name == "display" else str(child)
    folder = f"out/{name}"
    text = child.read_text(encoding="utf8").replace('"ticks": 12', '"ticks": 120')
    child.write_text(text, encoding="utf8")
    if name == "display":
        # Name the parent explicitly instead of inferring lineage from the output directory.
        before, after = '"housing.gw.py"', '"changed/housing.gw.py"'
        changed = child.parent / "changed"
        changed.mkdir()
        (changed / child.name).write_text(text.replace('"angle": 15.0', '"angle": 70.0'), encoding="utf8")
        rejected = '"missing/housing.gw.py"'
    else:
        before, after, rejected = '"angle": 15.0', '"angle": 70.0', '"angle": None'
    for state, out in (("base", "out"), ("edit", "out"), ("clean", "clean")):
        if state == "edit":
            elapsed, built = timed(gw.edit, program=program, base=base, replacements=[{"old": before, "new": after}])
        else:
            elapsed, built = timed(gw.build, program=program, out=out)
        files = inventory(built.bundle)
        if not files or not gw.check(bundle=built.bundle).ok:
            raise ValueError("missing or unverified build")
        history = gw.source(program=built.bundle, history=True).history
        record("edit", state=state, wall=elapsed, stages=built.timing_s, files=files,
               revisions=[row["source"] for row in history], fingerprint=built.fingerprint)
        if state == "base":
            base = built.source
            initial = files
            previous = history
        elif state == "edit":
            if initial == files or len(history) <= len(previous):
                raise ValueError("edit or history missing")
            edited_source = built.source
            edited, saved, fingerprint = files, history, built.fingerprint
        elif edited != files or fingerprint != built.fingerprint:
            raise ValueError("edited and fresh builds differ")
    size_report(gw, folder)
    kept = Path(program).read_bytes()
    try:
        gw.edit(program=program, base=edited_source, replacements=[{"old": after, "new": rejected}])
    except gw.GreenwareError as problem:
        record("rejected", code=problem.code)
        if problem.code != ("NO_PROGRAM" if name == "display" else "PROGRAM_FAILED"):
            raise
    else:
        raise ValueError("invalid input was accepted")
    if kept != Path(program).read_bytes():
        raise ValueError("failed edit changed the program")
    if (inventory(folder) != edited or gw.source(program=folder, history=True).history != saved
            or not gw.check(bundle=folder).ok):
        raise ValueError("failed edit changed last good bundle")
    record("rollback", verified=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("cuff", "housing", "edit", "display"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeats", type=int, choices=range(1, 11), default=3)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    os.chdir(args.output)
    os.environ["GREENWARE_BUILT_LIST"] = str(Path("state/built.txt").absolute())
    cli("init", "--path", "work")
    os.chdir("work")
    inputs = {}
    for fixture in sorted(FIXTURES.glob("*.py")):
        inputs[fixture.name] = digest(fixture.read_bytes())
        shutil.copyfile(fixture, Path("programs", fixture.name))
    import greenware as gw

    record("environment", case=args.case, os=platform.system(), arch=platform.machine(),
           python=platform.python_version(), greenware=gw.__version__, inputs=inputs)
    if args.case in ("cuff", "housing"):
        for _ in range(args.repeats):
            seconds, _ = timed(cli, "discover", "--capabilities")
            record("startup_and_discovery", wall=seconds)
        profiles(gw, args.case, args.repeats)
    else:
        changes(gw, "housing" if args.case == "edit" else "display")
    record("complete", ok=True)


if __name__ == "__main__":
    main()
