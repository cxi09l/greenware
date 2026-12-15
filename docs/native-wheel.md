# Use the optional native wheel

A source install runs the Python implementations without Rust. Use a native wheel
when repeated model builds or vegetation searches make the compiled loops useful.
The [local setup](installation.md) works without compiling anything.

## Check what is active

Run `greenware discover --capabilities` in the environment that builds the model.
The native section shows whether the extension is available, active and which functions
it supplies. Set `GREENWARE_NATIVE=0` in the calling process to select the Python
implementations. A plain wheel or a source install falls back automatically.

Every compiled function has a Python counterpart. The native path covers triangle
winding, cap triangulation, candidate pairs for flush faces, cover grid counts
and the optional meshoptimizer invocation and order selection. A faster candidate search still checks the selected tree with polygon union.

## Prepare the optimizer

Put Node on PATH to use optional ordering, simplification and compressed
web export. Both wheels and the checkout include the original
[meshoptimizer 1.1.1 npm archive](https://registry.npmjs.org/meshoptimizer/-/meshoptimizer-1.1.1.tgz)
at `greenware/levels/meshoptimizer-1.1.1.tgz`. Its MIT license and
copyright notice for Arseny Kapoulkine are in `package/LICENSE.md`
inside that archive. The package builder verifies its SHA-512 against
`package-lock.json`. Both implementations verify that digest before
reading the modules. The runtime needs no npm download.

`GREENWARE_MESHOPT_ARCHIVE` selects an explicit copy. An absolute
`npm_config_cache` selects a prepared npm cache. Both override the
packaged copy. Clear either setting to use the bundled archive again.

The order check preserves winding and duplicates. It compares predicted misses in a
cold 16-entry least recently used vertex cache and takes the order with fewer misses,
preferring meshoptimizer on a tie. Vertex storage follows first use. Run
`python scripts/measure_order.py out/check` to compare both orders on existing test
bundles. These are simulated fetches. They do not measure game frame time.

## Build and install

On the intended build host with uv, Rust and maturin, use the checkout's
Python environment under the exclusive drawing lock. Use the approved
toolchain pins (Rust 1.94.1 and maturin 1.10.2). Choose a fresh output
directory.

```sh
python scripts/one_at_a_time.py python scripts/build_wheels.py --out out/wheels
```

The script prepares a portable wheel and a platform wheel, verifies their
package files and metadata, then writes both paths and SHA-256 digests.
The native build replaces machine-specific source prefixes in Rust
diagnostics. The checks reject embedded build paths, stale helper files
and editor binaries. A path failure names its source, such as Cargo,
without revealing the local user directory.
Use `--python-only` to prepare the portable wheel without Rust.
Build the platform wheel once per operating system and
architecture. The `cp311-abi3` tag targets CPython's stable ABI from 3.11. The verification
script compares the file name and internal tags against the actual interpreter, then
installs the wheel in clean environments. [Install the matching wheel](installation.md#install-one-wheel)
directly by path.

## Platform verification

Use the same process on Windows, macOS and Linux. Build on the target operating system and architecture. In a clean environment, check the installed package with `python -m pip check` and `greenware discover --capabilities`. [Build the bench](../README.md#build-a-bench) and compare its dimensions, attachments and images with the portable wheel on the same machine. Confirm that the selected accelerator actually loads.

Native wheels have been tested on x86-64 Windows, x86-64 Linux and Apple silicon macOS.
On the Apple silicon runner, CPython 3.11, 3.12 and 3.13 each passed 50 checks with
the accelerator enabled and 50 with it disabled. Building from source without Rust
passed 38 checks per interpreter, with four skips. The Python 3.13 suite also ran
on Metal with a [controlled xatlas build](uv-portability.md). Intel Macs and macOS
editor imports still need their own checks.

For an editable source build, see the [workspace source settings](workspaces.md#source-paths).

## Verify changes to the extension or packaging

Run the normal Windows integration check once with `-Native`, under the
[exclusive drawing lock](../CONTRIBUTING.md). For an isolated packaging check from the
checkout with the locked development groups already active, run

```powershell
python scripts/one_at_a_time.py python scripts/check_native.py
```

It checks the plain package files in the wheel, installs it in clean Python 3.11,
3.12 and 3.13 environments, tests parity and pinned fingerprints with the extension
enabled and disabled and checks a source install without Rust.
