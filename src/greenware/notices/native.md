# Greenware native accelerator notices

Open the accompanying [native.zip](native.zip) to read the upstream texts.
Both wheel types include these notices. Only the native wheel contains the
compiled `_native_core` extension.

## Rust standard library

Rust 1.94.1 (e408947bf 2026-03-25). Copyright The Rust Project Developers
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
| --- | --- | --- | --- | --- |
| autocfg | 1.5.1 | Build | Apache-2.0 OR MIT | 27995d58ad5c, a60eea817514 |
| heck | 0.5.0 | Build | MIT OR Apache-2.0 | 7b63ecd5f190, a60eea817514 |
| indoc | 2.0.8 | Build | MIT OR Apache-2.0 | 23f18e03dc49, 62c7a1e35f56 |
| libc | 0.2.191 | Library | MIT OR Apache-2.0 | 123a331b5dbf, 62c7a1e35f56 |
| memoffset | 0.9.1 | Library | MIT | 3234ac558162 |
| once_cell | 1.21.4 | Library | MIT OR Apache-2.0 | 23f18e03dc49, a60eea817514 |
| portable-atomic | 1.15.0 | Target | Apache-2.0 OR MIT | 0d542e0c8804, 23f18e03dc49 |
| proc-macro2 | 1.0.107 | Build | MIT OR Apache-2.0 | 23f18e03dc49, 62c7a1e35f56 |
| pyo3 | 0.27.2 | Library | MIT OR Apache-2.0 | 32c76dbe0e73, afcbe3b2e6b3 |
| pyo3-build-config | 0.27.2 | Build | MIT OR Apache-2.0 | 32c76dbe0e73, afcbe3b2e6b3 |
| pyo3-ffi | 0.27.2 | Library | MIT OR Apache-2.0 | 32c76dbe0e73, afcbe3b2e6b3 |
| pyo3-macros | 0.27.2 | Build | MIT OR Apache-2.0 | 32c76dbe0e73, afcbe3b2e6b3 |
| pyo3-macros-backend | 0.27.2 | Build | MIT OR Apache-2.0 | 32c76dbe0e73, afcbe3b2e6b3 |
| quote | 1.0.47 | Build | MIT OR Apache-2.0 | 23f18e03dc49, 62c7a1e35f56 |
| rustversion | 1.0.23 | Build | MIT OR Apache-2.0 | 23f18e03dc49, 62c7a1e35f56 |
| syn | 2.0.119 | Build | MIT OR Apache-2.0 | 23f18e03dc49, 62c7a1e35f56 |
| target-lexicon | 0.13.6 | Build | Apache-2.0 WITH LLVM-exception | 268872b9816f |
| unicode-ident | 1.0.27 | Build | (MIT OR Apache-2.0) AND Unicode-3.0 | 23f18e03dc49, 62c7a1e35f56, f7db81051789 |
| unindent | 0.2.4 | Library | MIT OR Apache-2.0 | 23f18e03dc49, 62c7a1e35f56 |

Manifest SHA-256 `f3bbe1a13f7f5f4a7e69989acd20ed4ed01dbfe466b22078cb7974df0b725855`
