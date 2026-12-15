"""Locked Python packages for a local program. No package resolution while executing received code."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib

from greenware.errors import GreenwareError


def _bad(reason):
    return GreenwareError("PACKAGE_LOCK", reason, "In a trusted program folder run uv lock --script <program>, "
                          "then greenware packages --program <program> --fetch to cache its pinned wheels.")


def _invoke(cmd, directory):
    try:
        subprocess.run(cmd, cwd=directory, check=True, stdin=subprocess.DEVNULL, capture_output=True,
                       timeout=240)
    except (OSError, subprocess.SubprocessError):
        raise _bad("The script lock is stale or its pinned wheels are unavailable for this Python.") from None


def _safe_uv():
    uv = shutil.which("uv")
    if not uv or not Path(uv).is_absolute() or Path(uv).is_relative_to(Path.cwd()):
        raise _bad("A local installation of uv is needed for locked packages.")
    return uv


def requirements(script, lock, root):
    """Resolve nothing. Ask uv to validate only an inert copy of the manifest against the lock."""
    from packaging.requirements import InvalidRequirement, Requirement

    target = root / "requirements.txt"
    try:
        if not lock or len(lock) > 16 << 20:
            raise ValueError
        meta = tomllib.loads(lock.decode("utf-8"))
        deps = script["dependencies"]
        if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
            raise ValueError
        for text in deps:
            if Requirement(text).url is not None:
                raise ValueError
        for package in meta["package"]:
            if (package["source"] != {"registry": "https://pypi.org/simple"}
                    or not re.fullmatch(r"[A-Za-z0-9._-]+", package["name"])
                    or package["name"].lower() == "greenware"):
                raise ValueError
            for wheel in package["wheels"]:
                if (not wheel["url"].startswith("https://files.pythonhosted.org/packages/")
                        or not re.fullmatch("sha256:[a-f0-9]{64}", wheel["hash"])):
                    raise ValueError
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, InvalidRequirement):
        raise _bad("Expected a uv script lock with hashed Python wheels from PyPI.") from None

    stub = root / "input.py"
    lines = ["# /// script", "# dependencies = " + json.dumps(deps)]
    if "requires-python" in script:
        lines.append("# requires-python = " + json.dumps(script["requires-python"]))
    stub.write_text("\n".join([*lines, "# ///", ""]), encoding="utf-8")
    (root / "input.py.lock").write_bytes(lock)
    _invoke([_safe_uv(), "export", "--script", str(stub), "--locked", "--offline", "--no-config",
             "--no-header", "--no-annotate", "--format", "requirements-txt", "--output-file", str(target)], root)
    return target


def install(reqs, dest, *, fetch=False, linux=False):
    cmd = [_safe_uv(), "pip", "install", "--no-config", "--keyring-provider", "disabled", "--no-build",
           "--no-deps", "--require-hashes", "--target", str(dest), "-r", str(reqs)]
    if not fetch:
        cmd.append("--offline")
    if linux:
        cmd += ["--python-version", "3.13", "--python-platform", "x86_64-manylinux_2_28"]
    else:
        cmd += ["--python", sys.executable]
    _invoke(cmd, reqs.parent)


def locked(script, lock, *, fetch=False, prepare=False):
    """Publish a complete dependency directory only after uv verifies every wheel."""
    from greenware.ops.trust import _record
    from greenware.bundle.storage import path_lock
    from greenware.bundle.ids import canonical_json

    if not script.get("dependencies") or lock is None:
        return None
    from packaging.specifiers import SpecifierSet

    try:
        if ".".join(map(str, sys.version_info[:3])) not in SpecifierSet(script.get("requires-python", "")):
            raise _bad("The program's requires-python excludes this interpreter. Select a compatible Python.")
    except (TypeError, ValueError, AttributeError):
        raise _bad("The script's requires-python must be a valid Python version constraint.") from None
    key = sha256(lock + b"\0" + canonical_json(script) + b"\0" + sys.version.encode() + sys.platform.encode())
    dest = _record().parent / "python" / key.hexdigest()
    def ready():
        try:
            return (dest / ".ready").read_text(encoding="ascii") == key.hexdigest()
        except (OSError, ValueError):
            return False

    if ready():
        return dest
    # The source id of an old bundle intentionally excludes the lock. A familiar
    # program with a different lock must not cause an implicit installation.
    if not prepare:
        raise _bad("These exact locked requirements have not been prepared. Review the lock before installing.")
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with path_lock(dest, "install"):
            if ready():
                return dest
            with TemporaryDirectory(dir=dest.parent) as tmp:
                root = Path(tmp)
                reqs = requirements(script, lock, root)
                libs = root / "site"
                libs.mkdir()
                install(reqs, libs, fetch=fetch)
                (libs / ".ready").write_text(key.hexdigest(), encoding="ascii")
                os.rename(libs, dest)
    except OSError:
        raise _bad("The local wheel cache could not be prepared.") from None
    return dest


def versions(folder):
    from importlib.metadata import distributions
    return {d.metadata["Name"]: d.version for d in distributions(path=[str(folder)])}
