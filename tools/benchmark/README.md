# Preparing and measuring a run

Use the [build profile](#local-build-profile) for Greenware performance and the [adapter](#authoring-trials) for an agent or another authoring tool. No benchmark data is uploaded.

## Installed wheel smoke test

Install a wheel in a separate, activated environment. From the matching source checkout run the command below with a new output folder. The probe invokes the installed CLI with Python's safe import path, then uses the SDK and an isolated project with its own generated MCP configuration. It authorizes no external readers.

```sh
python scripts/one_at_a_time.py python -P tools/benchmark/check_install.py ../check-installed
```

Record the OS, architecture, Python version, distribution tags, native extension availability and graphics backend. The script checks the dial preview before and after an edit, source history and discovery and measurement parity. Reader detection only records the current configuration. Run actual imports separately. Inspect the pictures in the new directory before qualifying a platform.

## Local build profile

From a checkout with the locked development environment active, choose a **new** output path outside the repository for each case.

```sh
python scripts/one_at_a_time.py python tools/benchmark/profile_build.py cuff ../measure-cuff
python scripts/one_at_a_time.py python tools/benchmark/profile_build.py housing ../measure-housing
python scripts/one_at_a_time.py python tools/benchmark/profile_build.py edit ../measure-edit
python scripts/one_at_a_time.py python tools/benchmark/profile_build.py display ../measure-scene
```

Read `work/results.jsonl` in each output folder. Require a final `complete` record. Setup is outside the timer. Each fresh CLI invocation starts a new Python process. SDK calls share one process per case. The first SDK build is cold. The SDK preview measurements start after builds have already initialized the renderer. Runs share the OS file cache. Keep the first measurement and report spread, machine, driver and package version alongside any median.

The first two cases compare the same GLB bytes across processes, time a separate check, and compare decoded pixels. The last two make an explicit edit, compare to a full build in a new output directory, then reject a broken edit and check source bytes, GLBs and active history. The profiling script uses internal geometry helpers. Run it with the matching checkout. See [measurements and limitations](results.md).

## Authoring trials

Use a trusted local adapter for your harness. It receives a prepared working directory and runs one turn. Do setup, sign-in, version checks, tool discovery and any practice run in advance. Run one job at a time using a single shared evidence root. Choose a fresh sibling workspace for each trial. Set resource limits and timeouts in the harness. The runner executes the command you supply under your own account. A separate folder isolates files only.

1. Freeze the brief, reference image if used, camera settings, tool versions, model, reasoning, retry policy, machine and API price schedule. Record the version of each adapter. Disable unrelated connectors and context. Keep the same camera positions, lighting, resolution and scale across tools.
2. Prepare a JSON config outside the agent's directory. Replace the example labels, adapter path, checks and **illustrative** prices. Only mark a check true after it passes. Each input path is relative to the workspace. Use public labels with no personal data.
3. Have the adapter write `result.glb` and a `metrics.json` as described below. Preserve original failures. A revision or recovery starts in a new directory and names the previous run in `parent`. Include the previous editable source or source archive as `inputs.source`, and declare any human assistance.
4. Review final pictures separately for proportion, materials, occlusion, topology and the requested change. Use a GLB validator and verify the exported asset in a reader. A parsed container alone cannot establish a usable asset.

```json
{
  "id": "instrument-01",
  "phase": "initial",
  "assisted": false,
  "tool": "greenware",
  "tool_version": "example-build",
  "harness": "local-adapter",
  "harness_version": "example-1",
  "model": "example-model",
  "effort": "medium",
  "brief": "instrument",
  "camera": "three-views-v1",
  "inputs": {"prompt": "task.txt", "camera": "views.json", "reference": "reference.png"},
  "checks": {"environment": true, "preview": true, "export": true},
  "rates_date": "2026-12-15",
  "usd_per_million": {"input": 5, "read": 1, "write": 10, "output": 20},
  "command": ["python", "../adapter.py"]
}
```

```sh
python scripts/one_at_a_time.py python tools/benchmark/run_benchmark.py ../config.json ../evidence ../prepared-job
```

Use `initial`, `revision` or `recovery` for the phase. Revisions test intentional changes to a successful asset. A recovery gets a failed attempt to export. Include each attempt in the overall cost of reaching its result. The lock is scoped to the evidence root. After a hard interruption verify the process has exited before removing an abandoned empty `.running` directory. The local `private.log` may contain sensitive output. Review labels and hashes in `receipt.json` before sharing. Keep the raw command, environment and traces private.

Example metrics from a synthetic adapter test follow.

```json
{"input":1000,"read":700,"write":50,"output":120,"reasoning":90,"build_seconds":[0.8,1.3]}
```

Normalize the provider's input count to **include** cache reads and writes and the output count to **include** reasoning exactly once. Use zero only for known zero usage. Omit unavailable cache fields and the estimate will be null. One build duration per attempt includes rejected attempts. A failed process still gets a receipt. Missing or invalid metrics make the run incomplete.

For the example, 250 uncached inputs, 700 reads, 50 writes and 120 outputs at the example rates cost an estimated $0.00485. Reasoning is already included. For variable pricing, account for each request at its actual tier separately. The single-rate estimate cannot reproduce a subscription bill. First export is the first observed GLB container with a mesh list, polled about every 100 ms and at exit. Total wall time runs from adapter launch through exit. Build times sit inside wall time.

Adapter regression checks are in [the accounting tests](../../tests/test_benchmark_accounting.py) and [malformed output test](../../tests/test_benchmark_malformed.py).
