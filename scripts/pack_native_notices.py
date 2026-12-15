"""Pack the optional accelerator's notices without running Cargo, rustup or a network client.

--verify checks the checked-in pair against the Rust inputs without a toolchain.
--check additionally compares every notice to a local copy of its upstream source.
--write refreshes the pair. Review the target, compiler and license inventory before shipping.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import tarfile
import tomllib
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
RUST = ROOT / "rust"
OUT = ROOT / "src/greenware/notices"
REGISTRY = "registry+https://github.com/rust-lang/crates.io-index"
# Review this classification when adding a dependency or changing PyO3 features.
SCOPES = {
    "library": "libc memoffset once_cell pyo3 pyo3-ffi unindent",
    "build": "autocfg heck indoc proc-macro2 pyo3-build-config pyo3-macros "
             "pyo3-macros-backend quote rustversion syn target-lexicon unicode-ident",
    "target": "portable-atomic",
}
RUST_DOCS = ("COPYRIGHT-library.html", "licenses/Apache-2.0.txt", "licenses/MIT.txt",
             "licenses/BSD-2-Clause.txt", "licenses/Unicode-3.0.txt", "licenses/LLVM-exception.txt")


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def inputs(root=RUST):
    """Record the feature choices and full locked graph, allowing Git newline conversion."""
    files = {name: (root / name).read_bytes().replace(b"\r\n", b"\n") for name in ("Cargo.toml", "Cargo.lock")}
    graph = tomllib.loads(files["Cargo.lock"].decode())["package"]
    roles = {n: scope for scope, names in SCOPES.items() for n in names.split()}
    crates = {}
    for item in graph:
        name, version = item["name"], item["version"]
        if name == "greenware-native" and "source" not in item:
            continue
        if (item.get("source") != REGISTRY or name not in roles or name in crates
                or not re.fullmatch(r"[0-9A-Za-z.+-]+", version)
                or not re.fullmatch(r"[a-f0-9]{64}", item.get("checksum", ""))):
            raise ValueError(f"Review the dependency and scope for {name} {version}")
        crates[name] = dict(version=version, scope=roles[name], checksum=item["checksum"])
    if crates.keys() != roles.keys():
        raise ValueError("Update the notice inventory for the changed dependency set")
    return {name: digest(data) for name, data in files.items()}, crates


def crate(archive: Path, name: str, locked: dict):
    """Read exact upstream bytes from the digest-verified crate, including nested notices."""
    data = archive.read_bytes()
    if digest(data) != locked["checksum"]:
        raise ValueError(f"Cargo.lock checksum mismatch for {archive.name}")
    prefix = f"{name}-{locked['version']}/"
    notices = {}
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as tar:
        package = tomllib.loads(tar.extractfile(prefix + "Cargo.toml").read().decode())["package"]
        if package["name"] != name or package["version"] != locked["version"] or not package.get("license"):
            raise ValueError(f"Review the manifest for {name}")
        for member in tar:
            path = PurePosixPath(member.name)
            if member.isfile() and path.name.upper().startswith(("LICENSE", "COPYING", "COPYRIGHT", "NOTICE")):
                source = path.relative_to(prefix).as_posix()
                if source in notices or ".." in path.parts:
                    raise ValueError(f"Invalid notice name in {name}")
                notices[source] = tar.extractfile(member).read()
    if not notices or not all(value.strip() for value in notices.values()):
        raise ValueError(f"Missing license text for {name}")
    return package["license"], notices


def rust_docs(toolchain: Path):
    """Use the distribution manifest of the selected local Rust installation."""
    manifest = (toolchain / "lib/rustlib/multirust-channel-manifest.toml").read_bytes()
    packages = tomllib.loads(manifest.decode())["pkg"]
    version = packages["rustc"]["version"]
    if version != packages["rust-std"]["version"] or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+ \([a-f0-9]+ [0-9-]+\)", version):
        raise ValueError("Check that the Rust release and standard library match")
    root = toolchain / "share/doc/rust"
    texts = {"rust/" + name: (root / name).read_bytes() for name in RUST_DOCS}
    if b"The Rust Project Developers" not in texts["rust/COPYRIGHT-library.html"] or not all(texts.values()):
        raise ValueError("Review the standard library copyright and accompanying texts")
    return version, texts


def collect(cache: Path, toolchain: Path):
    sources, packages = inputs()
    version, files = rust_docs(toolchain)
    for name, info in packages.items():
        path = cache / f"{name}-{info['version']}.crate"
        info["license"], texts = crate(path, name, info)
        info["notices"] = {}
        for source, data in texts.items():
            # Keep multiple references to a shared upstream text in the inventory.
            key = f"crates/{digest(data)[:12]}.txt"
            if files.setdefault(key, data) != data:
                raise ValueError("Notice key collision")
            info["notices"][source] = key
    manifest = dict(inputs=sources, rust=version, packages=packages,
                    hashes={k: digest(data) for k, data in files.items()})
    files["manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    return files


def index(files: dict[str, bytes]) -> bytes:
    m = json.loads(files["manifest.json"])
    lines = [f"""# Greenware native accelerator notices

Open the accompanying [native.zip](native.zip) to read the upstream texts.
Both wheel types include these notices. Only the native wheel contains the
compiled `_native_core` extension.

## Rust standard library

Rust {m['rust']}. Copyright The Rust Project Developers
(see https://thanks.rust-lang.org) and the contributors identified in
`rust/COPYRIGHT-library.html`. The library uses Apache-2.0 or MIT terms
with the exceptions listed there. Its license texts are in `rust/licenses/`.
The upstream record includes dependencies for multiple targets.

This snapshot describes one Rust release. For a build using another toolchain,
compare the matching standard library notices before distributing that build.

## Locked build inputs

This table covers Cargo's whole dependency lock. It cannot tell which code
survives linking. **Library** covers PyO3 and support libraries.
**Build** covers build scripts, procedural macros and their dependencies.
**Target** covers support for platforms without 64-bit atomic operations.

Each text ID refers to `crates/<id>.txt` inside the archive. Identical texts
share one ID. `manifest.json` maps each original path to its copy and gives
crate checksums and SHA-256 digests of the Rust inputs and notice texts.

| Crate | Version | Scope | Declared license | Text IDs |
| --- | --- | --- | --- | --- |"""]
    for name, p in sorted(m["packages"].items()):
        ids = sorted({PurePosixPath(key).stem for key in p["notices"].values()})
        lines.append(f"| {name} | {p['version']} | {p['scope'].title()} | {p['license']} | {', '.join(ids)} |")
    lines += ["", f"Manifest SHA-256 `{digest(files['manifest.json'])}`", ""]
    return "\n".join(lines).encode()


def pack(files):
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        for name, data in sorted(files.items()):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=ZIP_DEFLATED)
    return out.getvalue()


def verify(markdown: bytes, packed: bytes, root=RUST):
    """Verify the pair, including the full dependency graph, without local caches."""
    with ZipFile(BytesIO(packed)) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
        if len(files) != len(archive.namelist()):
            raise ValueError("Duplicate native notice entry")
    m = json.loads(files["manifest.json"])
    sources, packages = inputs(root)
    if m["inputs"] != sources or m["packages"].keys() != packages.keys():
        raise ValueError("Native notices differ from Cargo.toml or Cargo.lock")
    required = {"rust/" + name for name in RUST_DOCS}
    for name, locked in packages.items():
        p = m["packages"][name]
        if any(p[k] != v for k, v in locked.items()) or not p["license"] or not p["notices"]:
            raise ValueError(f"Notice inventory differs for {name}")
        for key in p["notices"].values():
            if key != f"crates/{m['hashes'][key][:12]}.txt":
                raise ValueError(f"Invalid notice reference for {name}")
            required.add(key)
    if files.keys() != required | {"manifest.json"} or m["hashes"] != {k: digest(files[k]) for k in required}:
        raise ValueError("Missing, additional or altered native notice text")
    if markdown.replace(b"\r\n", b"\n") != index(files):
        raise ValueError("The native notice index differs from its manifest")
    return files


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", action="store_true", help="check the shipped pair against Cargo inputs")
    mode.add_argument("--check", action="store_true", help="also compare with cached upstream bytes")
    mode.add_argument("--write", action="store_true", help="regenerate for a reviewed compiler and lock")
    cli.add_argument("--cargo-cache", type=Path, help="directory containing the locked .crate archives")
    cli.add_argument("--toolchain", type=Path, help="installed Rust sysroot containing documentation and manifest")
    args = cli.parse_args(argv)
    md, z = OUT / "native.md", OUT / "native.zip"
    if not args.write:
        files = verify(md.read_bytes(), z.read_bytes())
    if not args.verify:
        cargo = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo"))
        rustup = Path(os.environ.get("RUSTUP_HOME", Path.home() / ".rustup"))
        cache = args.cargo_cache or cargo / "registry/cache/index.crates.io-1949cf8c6b5b557f"
        toolchain = args.toolchain or rustup / "toolchains/stable-x86_64-pc-windows-msvc"
        upstream = collect(cache, toolchain)
        if args.check and upstream != files:
            raise ValueError("Upstream notices differ. Check --toolchain and the dependency cache before refreshing.")
        if args.write:
            body, archive = index(upstream), pack(upstream)
            files = verify(body, archive)
            OUT.mkdir(parents=True, exist_ok=True)
            z.write_bytes(archive)
            md.write_bytes(body)
    m = json.loads(files["manifest.json"])
    print(f"Rust {m['rust']}, {len(m['packages'])} locked crates, {len(m['hashes'])} notice files")


if __name__ == "__main__":
    try:
        main()
    except (BadZipFile, OSError, tarfile.TarError, ValueError, KeyError) as error:
        raise SystemExit(str(error)) from error
