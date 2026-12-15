"""Build a private local Docker image from a frozen checkout and hashed wheels."""
from __future__ import annotations

import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from greenware.run import isolate, packages
from greenware.run.recipe import declared_inputs

ROOT = Path(__file__).resolve().parents[1]
BASE = "python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7"


def call(args):
    subprocess.run(args, check=True, cwd=ROOT, stdin=subprocess.DEVNULL, timeout=300)


def build_identity():
    """Invalidate the final wheel layer on recipe, Python image or dependency changes."""
    key = sha256(BASE.encode())
    for path in (Path(__file__), ROOT / "pyproject.toml", ROOT / "uv.lock"):
        key.update(sha256(path.read_bytes()).digest())
    return key.hexdigest()


def cached(docker, reference):
    if not reference.is_file():
        return None
    with reference.open("r", encoding="ascii") as f:
        image = f.readline(100).strip()
        if f.readline(100).strip() != build_identity():
            return None
    if re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        result = subprocess.run([*docker, "image", "inspect", "--format", "{{.Id}}", image],
                                capture_output=True, text=True, timeout=15)
        if result.returncode == 0 and result.stdout.strip() == image:
            return image
    return None


def layer(docker, dest, base, destination, installed):
    # Only hashed wheels or our own wheel go into the build context. Keep the
    # private parent closed while the numeric unprivileged UID can read the files.
    for folder, _, files in os.walk(dest):
        Path(folder).chmod(0o755)
        for name in files:
            path = Path(folder) / name
            if not path.is_symlink():
                path.chmod(0o755 if os.access(path, os.X_OK) else 0o644)
    context = dest.parent
    (context / "Dockerfile").write_text(
        f"FROM {base}\nCOPY site/ {destination}/\n"
        "ENV PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 HOME=/output TMPDIR=/output "
        "OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1\n"
        "USER 65534:65534\n", encoding="utf-8")
    image_id = context.with_suffix(".id")
    call([*docker, "build", "--platform=linux/amd64", "--network=none", "--pull=false",
          "--iidfile", str(image_id), str(context)])
    image = image_id.read_text(encoding="ascii").strip()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise RuntimeError("Docker did not return an immutable image ID.")
    installed.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=installed.parent) as work:
        saved = Path(work) / "image"
        saved.write_text(image + "\n" + build_identity() + "\n", encoding="ascii")
        saved.replace(installed)
    return image


SITE = "/usr/local/lib/python3.13/site-packages"


def dependencies(uv, temp, docker, fetch):
    requirements = temp / "requirements.txt"
    call([uv, "export", "--locked", "--offline", "--no-config", "--no-dev", "--no-emit-project",
          "--no-header", "--no-annotate", "--extra", "runner", "--extra", "skin",
          "--extra", "solids", "--extra", "unwrap", "--quiet", "--output-file", str(requirements)])
    digest = sha256(b"greenware-linux-amd64-1\0" + BASE.encode() + requirements.read_bytes()).hexdigest()
    installed = isolate.config_path().parents[1] / "dependencies" / (digest + ".id")
    if image := cached(docker, installed):
        return image
    if fetch:
        call([*docker, "pull", "--platform=linux/amd64", BASE])
    call([*docker, "image", "inspect", "--format", "{{.Id}}", BASE])
    dest = temp / "packages" / "site"
    dest.mkdir(parents=True)
    packages.install(requirements, dest, fetch=fetch, linux=True)
    return layer(docker, dest, BASE, SITE, installed)


def prepare(*, fetch=False, program=None):
    """Do not send this checkout, an author's program or Docker credentials as build context."""
    lock = b""
    if program:
        script, declared = declared_inputs(program, program.read_text(encoding="utf-8-sig"))
        lock = declared.get(program.name + ".lock", b"")
        if not script.get("dependencies") or not lock:
            raise ValueError("Give a reviewed local script with inline requirements and a complete adjacent uv lock.")
    if lock:
        # Refresh the base identity first. A stale parent cannot validate a script layer.
        prepare(fetch=fetch)
    installed = isolate.config_path(lock)
    with TemporaryDirectory(prefix="gw-image-") as tmp:
        temp = Path(tmp)
        config = temp / "client"
        config.mkdir()
        docker = isolate.docker(config)
        if image := cached(docker, installed):
            return image
        uv = packages._safe_uv()
        dest = temp / "context" / "site"
        dest.mkdir(parents=True)
        if lock:
            base = isolate.image_for(b"")
            call([*docker, "image", "inspect", "--format", "{{.Id}}", base])
            requirements = packages.requirements(script, lock, temp)
            packages.install(requirements, dest, fetch=fetch, linux=True)
            return layer(docker, dest, base, "/opt/locked", installed)
        base = dependencies(uv, temp, docker, fetch)
        call([uv, "build", "--wheel", "--offline", "--no-config", "--out-dir", str(temp)])
        wheel, = temp.glob("greenware-*.whl")
        call([uv, "pip", "install", "--no-config", "--offline", "--no-deps", "--target", str(dest), str(wheel)])
        return layer(docker, dest, base, SITE, installed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="Allow downloading the pinned base and hashed wheels.")
    parser.add_argument("--program", type=Path, help="Local reviewed program with an adjacent uv script lock.")
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("Prepare the image locally on a Linux host with Docker.")
    print(prepare(fetch=args.fetch, program=args.program.resolve() if args.program else None))
