# Local build and preview measurements

A development checkout based on 0.1.2, before the 0.1.3 version bump. Linux x86-64, Python 3.13.14, integrated Radeon Vega 10, RADV Vulkan. Three fresh CLI processes and one Python process with three calls per case on the same machine. Results are seconds of elapsed time. These are short development probes, with no model inference or comparison to other products.

| Work | Cuff, 2,340 triangles | Instrument with 120 ticks, 5,024 triangles |
|---|---:|---:|
| CLI start and discovery, range | 1.11–1.20 | 1.04–1.21 |
| CLI build, median (range) | 4.86 (4.83–4.96) | 5.72 (5.07–5.74) |
| First SDK build | 3.94 | 4.14 |
| Next two SDK builds | 0.98, 1.02 | 1.39, 1.29 |
| Separate rebuild check, range | 0.88–0.97 | 1.01–1.19 |
| Separate intersection probe, range | 0.017–0.017 | 0.149–0.184 |
| Fresh CLI orbit, range | 3.89–4.05 | 3.85–4.22 |
| First orbit after SDK builds | 0.25 | 0.29 |
| Next two SDK orbits | 0.15, 0.15 | 0.19, 0.20 |

Median internal CLI build stages follow. Start and discovery include command parsing and catalog work. They are a separate probe. The intersection probe checks the emitted triangles of each part independently. No crossings or unchecked parts were reported in that probe. Neither probe should be added to build time.

| Stage | Cuff | Instrument |
|---|---:|---:|
| Program | 1.09 | 1.21 |
| Drawing geometry | 0.01 | 0.12 |
| Measurements | 0.08 | 0.18 |
| Pictures | 2.27 | 2.44 |
| Packing and writing | 0.05 | 0.03 |

## What to try first

1. **Reuse a Python process for repeated reviews in one workspace.** All six builds of each fixture produced identical GLB bytes. Repeated orbit pixels matched exactly. Changing the view, shape or material changed the image. Restoring the inputs restored the original pixels. The observed difference includes CLI startup, library loading and graphics initialization. This experiment cannot isolate the device cost alone.
2. **Measure program startup on larger projects.** Once the renderer was warm, program execution dominated the measured builds. Keep the existing process boundary for authored code. Before moving work to native code, compare the Python and native builds for file and pixel equivalence on the same hardware.
3. **Keep full rebuilds for now.** In one warm run a needle edit took 1.40 s and a fresh output took 1.36 s. Editing a scene to use the modified instrument at four placements took 2.93 s and a fresh output took 3.09 s. Both paths performed full builds. These single pairs do not establish a speedup. The unchanged cuff GLB stayed identical. The modified instrument and scene GLBs changed. Edited results matched clean GLBs and fingerprints. An invalid angle and a missing scene child were both rejected without losing the active revision.

For a future cache, separate geometry reuse from publication. Include source bytes, transitive inputs, parameters, material assignments, merge mode, version, backend and trust scope in the key. Invalidate dependent scene nodes on a changed child. Always validate and record the correct parent before replacing a bundle. A previous file in the output folder alone cannot establish lineage.

Avoid a machine-wide persistent renderer. Keep one owner per workspace and process, serialize GPU work under the drawing queue, bound retained device and texture resources, and release them when the process exits. If the process crashes or a device is lost, discard its state and start fresh from a checked bundle. A service would also need an idle timeout, memory limits, crash and shutdown tests, and invalidation for cameras, materials and bundle generation. These experiments did not qualify a service.

## CLI authoring and revision trials for 0.1.3

Four fresh Codex CLI 0.174.0 sessions used the published Windows wheel, CPython 3.13, Vulkan on an RTX 3070 and GPT-6.3 Astra at medium effort. Each session had one task, CLI access and no connectors. Each edit started with a copy of the previous source. The [runner](README.md#authoring-trials) ran one job at a time after installation and queue wait. We checked input hashes, the copied GLB against its bundle and the final source against the bundled program after newline normalization.

| Task | Export (s) | Wall (s) | Build calls | Build time (s) | Fresh input | Cache reads | Output | Of which reasoning | Est. USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Radio, recovered | 352.8 | 358.7 | 5 | 42.6 | 36,618 | 1,137,207 | 5,464 | 355 | 0.966 |
| Fold handle, recolor knobs, refine feet | 76.2 | 82.5 | 1 | 10.9 | 23,664 | 224,082 | 1,405 | 18 | 0.335 |
| Ribbed planter with jade plant | 139.0 | 143.8 | 1 | 9.2 | 26,887 | 242,579 | 3,356 | 57 | 0.446 |
| Widen saucer and add band | 85.0 | 91.9 | 1 | 9.2 | 15,949 | 170,039 | 1,823 | 57 | 0.269 |

Export is time to the first valid copy at the requested destination. Wall time includes discovery, verification and the final response. Build time sums elapsed command intervals, including failures. The radio started with a loose file. Two ordinary builds failed with [a Windows temporary folder error](https://github.com/instruktlabs/greenware/issues/20). The agent worked around it inside its process and built three times. A trace audit corrected a help command counted as a build and three missed wrapped calls. The other sessions used initialized workspaces and each succeeded with one ordinary build.

The trial rates recorded on 15 December 2026 were $8 per million fresh input tokens, $0.40 per million cached input tokens and $40 per million output tokens. No cache writes were reported separately. These are estimates. The small sample and setup change limit comparisons across rows.
