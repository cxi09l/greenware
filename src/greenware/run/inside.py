"""Image entry point. The host still treats every byte this process sends as untrusted."""
from __future__ import annotations

import ctypes
import errno
import json
import os
from pathlib import Path
import struct
import sys


def _deny_sockets():
    """Add a filter to the engine's default policy. Never replace or relax that policy."""
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    ctx = lib.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    if not ctx:
        raise RuntimeError("No socket filter")
    try:
        for name in (b"socket", b"socketpair"):
            number = lib.seccomp_syscall_resolve_name(name)
            if number < 0 or lib.seccomp_rule_add(ctx, 0x00050000 | errno.EPERM, number, 0):
                raise RuntimeError("Missing socket restriction")
        if lib.seccomp_load(ctx):
            raise RuntimeError("Cannot install socket restrictions")
    finally:
        lib.seccomp_release(ctx)


def _check_limits(cgroup):
    # Some Docker installations accept resource flags but warn that the kernel
    # ignored them. Refuse before reading a program on an unbounded worker.
    memory = int((cgroup / "memory.max").read_text())
    pids = int((cgroup / "pids.max").read_text())
    quota, period = map(int, (cgroup / "cpu.max").read_text().split())
    if not (0 < memory <= 1024 << 20 and 0 < pids <= 64 and 0 < quota <= 1.5 * period):
        raise RuntimeError("The requested cgroup limits are not active.")


def _requirements(program):
    from importlib import metadata
    from packaging.requirements import Requirement
    from packaging.specifiers import SpecifierSet
    from greenware.run.recipe import _script_metadata

    script = _script_metadata(program.read_text(encoding="utf-8-sig"))
    version = ".".join(map(str, sys.version_info[:3]))
    if version not in SpecifierSet(script.get("requires-python", "")):
        raise ValueError("The requested Python version differs from the image.")
    deps = script.get("dependencies", [])
    if not isinstance(deps, list):
        raise ValueError("Expected an inline list of dependencies.")
    for text in deps:
        req = Requirement(text)
        if req.marker and not req.marker.evaluate():
            continue
        if req.url or metadata.version(req.name) not in req.specifier:
            raise ValueError("The prepared image does not match this program's requirements.")


def main():
    from greenware.run import child

    _check_limits(Path("/sys/fs/cgroup"))
    _deny_sockets()
    request = json.loads(Path("/request/request.json").read_bytes())
    program = Path("/request/files") / request["entry"]
    params = Path("/output/params.json")
    out = Path("/output/record.json")
    params.write_text(json.dumps(request["params"]), encoding="utf-8")
    os.chdir(program.parent)
    if Path("/opt/locked").is_dir():
        sys.path.insert(0, "/opt/locked")
    # A normal print from an author must not become part of the returned record.
    with os.fdopen(os.dup(1), "wb") as channel, open(os.devnull, "w") as sink:
        os.dup2(sink.fileno(), 1)
        try:
            _requirements(program)
        except Exception:
            child._fail(str(out), "MISSING_PACKAGE",
                        "Check the Python version and prepare an image that matches the declared packages.",
                        "Check the program's script lock.")
        else:
            sys.path.insert(0, str(program.parent))
            child.main(str(program), str(params), str(out))
        data = out.read_bytes()
        binary = out.with_suffix(".bin")
        blob = binary.read_bytes() if binary.is_file() else b""
        channel.write(struct.pack("!QQ", len(data), len(blob)))
        channel.write(data)
        channel.write(blob)


if __name__ == "__main__":
    main()
