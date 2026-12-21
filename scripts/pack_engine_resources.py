"""Refresh the wheel's engine resources from the checkout and its locked three.js installation."""
import argparse
import json
from pathlib import Path
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "src/greenware/engine-resources.zip"
THREE = ("LICENSE", "package.json", "build/three.module.js", "build/three.core.js",
         "examples/jsm/loaders/GLTFLoader.js", "examples/jsm/utils/BufferGeometryUtils.js",
         "examples/jsm/utils/SkeletonUtils.js", "examples/jsm/libs/meshopt_decoder.module.js",
         "examples/jsm/lighting/LightProbeGridWebGL.js", "examples/jsm/lighting/LightProbeGridUtils.js")


def members(dependencies):
    lock = json.loads((ROOT / "package-lock.json").read_bytes())["packages"]["node_modules/three"]
    package = dependencies / "three"
    if json.loads((package / "package.json").read_bytes())["version"] != lock["version"]:
        raise ValueError("Use the three.js version recorded in package-lock.json")
    names = subprocess.check_output(["git", "ls-files", "-z", "--", "importers"], cwd=ROOT).decode().split("\0")
    files = {name: ROOT / name for name in names if name}
    files.update({name: ROOT / name for name in ("LICENSE", "NOTICE")})
    files.update({f"node_modules/three/{name}": package / name for name in THREE})
    # The current scripts, manifests and engine metadata are text. Preserve future binary assets.
    result = {}
    for name, path in sorted(files.items()):
        data = path.read_bytes()
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            pass
        else:
            if b"\x00" not in data:
                data = data.replace(b"\r\n", b"\n")
        result[name] = data
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--node-modules", type=Path, default=ROOT / "node_modules")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    expected = members(args.node_modules)
    if args.check:
        with ZipFile(ARCHIVE) as archive:
            if {name: archive.read(name) for name in archive.namelist()} != expected:
                raise SystemExit("Engine resources differ. Run scripts/pack_engine_resources.py")
    else:
        with ZipFile(ARCHIVE, "w") as archive:
            for name, data in expected.items():
                info = ZipInfo(name)
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, data, compress_type=ZIP_DEFLATED)
