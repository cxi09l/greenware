# Contributing to Greenware

A five-line program that reproduces a broken join makes a useful contribution. So does a clearer example, a guide correction or a fix that protects a saved scene. We welcome work on Windows, macOS and Linux. Start with the tools you already have.

## Set up a checkout

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and Node with npm, then run the block for your system from the checkout root. The [installation guide](docs/installation.md#work-from-a-clone) covers the installer and platform requirements.

**Windows · PowerShell 7**

```powershell
uv sync --locked --python 3.13 --all-extras --all-groups
npm ci --ignore-scripts
. ./.venv/Scripts/Activate.ps1
greenware discover --capabilities
```

**macOS · zsh** and **Linux · bash**

```sh
uv sync --locked --python 3.13 --all-extras --all-groups
npm ci --ignore-scripts
source .venv/bin/activate
greenware discover --capabilities
```

You don't need any game editor for most changes. To check an importer, [point Greenware at the editors you have](docs/installation.md#point-greenware-at-your-editors) and see [which editors run on which system](docs/installation.md#editors-on-each-system).

## Try one change

1. [Build the bench](README.md#build-a-bench) in a fresh project directory, then change its width. Check whether both sitting points still line up with the supports.
2. Tell us where the result or the explanation surprised you. A small correction to the example or the guide makes a good first pull request.

For another starting point, search `greenware examples --tag technique`. When sharing a technique, explain the one thing it teaches, provide an edit someone else can try and say how to recognize a good result. [Browse the example categories](docs/example-library.md).

## Run the focused checks

Run the test file for the area you changed through the drawing queue. The `--shared` flag lets small checks share a machine. Here is the command for the example library.

**Windows · PowerShell 7**

```powershell
$py = (Resolve-Path .venv/Scripts/python.exe).Path
& $py scripts/one_at_a_time.py --shared $py -m pytest -q tests/test_example_library.py
```

**macOS · zsh** and **Linux · bash**

```sh
py="$PWD/.venv/bin/python"
"$py" scripts/one_at_a_time.py --shared "$py" -m pytest -q tests/test_example_library.py
```

Engine tests run alone. For Blender, remove `--shared` and replace `tests/test_example_library.py` with `-m "engine and blender"`. Maintainers handle the full integration run and the required engine checks.

The Windows engine stage reuses Unreal for asset checks, starting a fresh preview world for each import. Saved scenes, project changes and tests that need a new process still get cold starts. Set `GREENWARE_WARM_EDITORS=0` to diagnose a difference. Ordinary `greenware matrix` calls always start cold.

For local comparisons, run `scripts/warm_equivalence.py` under the exclusive drawing lock. Use `--engines unreal three blender` with a fresh `--out` folder. The report retains raw receipts and images. Chrome creates fresh object IDs, so compare their one-to-one references within each import. Blender writes render times into PNG headers, so compare the decoded pixels exactly. The Chrome and Blender paths are opt-in through `GREENWARE_WARM_ENGINES=unreal,three,blender`. Blender starts a fresh process ahead of each job to preserve its object IDs. Unity and Godot still start cold.

## Ask a question

Open an issue to ask a question, or to discuss a larger change before you start on it. Say which system and editor you use.

## Report a problem

Include the smallest trusted program that reproduces it, the command you ran, your expected result and what happened. Include your operating system, architecture, Python version and the relevant lines from `greenware discover --capabilities`. For an importer, give the editor version and the change that was lost after reopening the project.

Use a neutral example that you have permission to share. Remove private paths, credentials, customer work and reference material. Send security reports privately to the maintainers. Keep sensitive details out of public issues.

## What a good pull request includes

- **One change**, with a focused regression test that fails for the right reason before the fix. Never weaken or delete an existing test to make it pass.
- **What changed for the author** and any public interface change, explained in the matching [guide](docs/README.md).
- **How to repeat your check**, what you tested, on which system, and what you couldn't test.
- **For a model change,** the same view before and after.
- **For a game update,** a failed replacement, then a valid one. Save, reopen and confirm that game-owned edits survive. See [rehearsing an update](docs/engines.md#rehearse-an-update).

Maintainers coordinate an independent review. If your change fixes a saved scene, include the steps to recreate it in a fresh project.

## Licensing your contribution

- **Core and example programs.** Greenware's core is under [Apache 2.0](LICENSE). Unless you say otherwise, a contribution you submit is licensed under the same terms, as section 5 of the license describes. Send only code you have the right to contribute and keep existing notices intact.
- **Blender add-on.** Submit Blender-specific code under GPL-3.0-or-later. Shared helpers retain their Apache 2.0 terms. See the [add-on notice](importers/greenware-blender/greenware_blender/NOTICE) for the file list.
- **Art.** Original showcase art you contribute is dedicated under [CC0 1.0](CC0-1.0.txt), like the [existing showcase assets](LICENSING.md#showcase-art). Make sure it is entirely your own work. Name the source and license of anything else you include. Don't submit third-party characters, reference images or brand marks.

See [licensing and third-party notices](LICENSING.md) for what each license covers.

## Keep the installed copies current

Run these checks at the root of a Git clone after the setup above. The engine packer
reads the tracked importer list from the Git index and three.js from the locked npm
installation. Stage any new importer source files before packing. When working from
a downloaded source archive without Git metadata, use the bundled snapshots as supplied.
Use a Git clone to refresh the engine archive.

```sh
python scripts/pack_examples.py --check
python scripts/pack_engine_resources.py --check
python scripts/pack_native_notices.py --verify
```

If you changed an example workshop or importer, run its packer without `--check`
and review the updated ZIP alongside the source. Run the checks again before
submitting the change. See [building a wheel](docs/native-wheel.md) for the local
package build and the checks that need a Rust toolchain.
