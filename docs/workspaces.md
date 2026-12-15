# Set up, move or repair a workspace

A workspace is a project folder. Install Greenware with `python -m pip install greenware` in your active environment.
Keep the editable programs, finished bundles and `.greenware` folder together.

## Start with a new project

Choose one setup. For CLI or Python SDK work with local guides and no MCP launcher, run
`greenware init --path my-models --skills`. For MCP, choose your client instead.
Both setups support CLI and SDK calls. If the folder already has MCP settings,
you can leave them in place and use the CLI directly. Keep the existing folder.

```sh
greenware init --path my-models --harness codex --targets three godot
greenware workspace --path my-models
cd my-models
greenware discover --capabilities
```

Confirm that the reported root is your new folder. Author in `programs/`, inspect
bundles under `out/` and retain the history under `.greenware/`. A new `init`
refuses to overwrite a workspace.

## After a move or an upgrade

Run the following from the moved workspace using a trusted local installation of
Greenware. If you moved a virtual environment, set that environment aside and recreate
it after checking the source path. The first command only inspects the setup.

```sh
greenware workspace
greenware workspace --action repair
greenware workspace --action upgrade
```

Choose the action you need. Repair restores missing setup files. Upgrade also
refreshes files that still match their recorded templates and updates the setup
record. It can fix the path in a generated launcher after a move. Neither command
installs dependencies, runs your asset programs or adds a native execution grant.

- **Missing** lists files the setup can restore.
- **Outdated** lists generated files that an upgrade can refresh.
- **Kept** lists files the owner controls. Compare these with a fresh sample if you
  want to adopt parts of a newer guide.
- **Issues** names settings that need manual attention. Check the command's exit code.
  A nonzero result can mean some repairs succeeded while other issues remain.

An older project can lack a setup record. Upgrade adopts matching templates, keeps
unrecognized edits and records its decisions. If several clients have configuration
files, add `--harness` with the original client name. To change settings deliberately,
use `greenware targets --use three godot` for the targets or edit the client entry
as described below. Recheck after updating. Review any received programs again in
the new location using the [trust guide](program-trust.md).

## Source paths

After a PyPI install, `greenware init` pins your installed Greenware version in
`pyproject.toml`. No local wheel or checkout is needed. Run `greenware workspace`
inside the project to inspect its setup. After updating Greenware, review the report
before using `greenware workspace --action upgrade` to refresh managed files.

If you installed a local wheel or checkout, the path appears under `[tool.uv.sources]`.
Paths on the same drive are relative so the two folders can travel together.
Paths across drives on Windows are absolute.

For a checkout, retain the editable setting.

```toml
[tool.uv.sources]
greenware = { path = "../greenware", editable = true }
```

For a wheel, use its actual local filename and omit `editable`. Check the source
before running `uv sync` in the workspace. Keep the original file or checkout available.

The workspace can use a separate Python environment. Include the extras the model
and importer need in the existing `[project]` section. For example, a skinned
character going to three.js needs the weight solver and the browser driver.

```toml
dependencies = ["greenware[skin,three]"]
```

An explicit `--targets three` includes the driver in a new project. Omitting
`--targets` keeps the base dependency even though the default matrix includes
three.js. Choosing targets later leaves the project file untouched. Use
`greenware workspace --action upgrade` to refresh an unchanged template. For an
edited dependency list, add the extra yourself and keep the other entries.
Run `uv sync` and then `uv run greenware discover --capabilities` here. The
browser driver still needs an installed browser. Check which Python the agent
launcher uses, since it can point to the original installation.

## Client settings

A launcher names an absolute Python path and a workspace path. When Greenware keeps
an edited launcher, generate a sample in an unused folder and compare only its
Greenware entry. For example, to get a Claude Code configuration, run

```sh
greenware init --path greenware-guide-example --harness claude-code
```

Keep the owner's other servers and settings. Set the path after `--workspace` to the
real workspace and use the Python with Greenware installed. If the agent guide
includes a fallback command, update that path too.

| Harness | Config containing the Greenware server entry |
|---|---|
| Claude Code | `.mcp.json` |
| Codex | `.codex/config.toml` |
| Cursor | `.cursor/mcp.json` |
| OpenCode | `opencode.json` |
| Copilot | `.vscode/mcp.json` |
| Antigravity | `.agents/mcp_config.json` |

Use the names `claude-code`, `codex`, `cursor`, `opencode`, `copilot` and `antigravity`
with `--harness`. OpenCode 2 entries use `mcp.servers.greenware` with `protocol` set
to `legacy` and `codemode` set to false to expose individual tools. An upgrade replaces
a recognized stock OpenCode 1 entry. Compare a customized configuration with a new sample
before migrating the Greenware block by hand.

Restart the harness and call MCP `discover` with `capabilities` set to true. Check that the answer
reports the new workspace root. If a client loses a tool or picture, try the
[local client comparison](harnesses.md).

## Deliver a dated copy

Use `stamp` when a teammate or a game needs an identifiable result of a session.
Choose a new destination for each delivery. Both forms check the complete original.
No existing output folder is replaced.

```sh
greenware stamp --bundle out/bench --out handoff/bench-author
greenware stamp --bundle out/bench --out handoff/bench-game --runtime
```

Point the importer at the new `bundle/` folder. Its sibling `stamp.json` records
UTC time, the Greenware version and implementation making the copy, original
builders from available recipes, the fingerprint, generation and SHA-256 of each
file. The game form omits programs and parts records. Use the author form when
someone will revise the asset. A full scene carries its placed assets as well.

The same functions are available to local Python scripts.

```python
from greenware.workspace import maintain, stamp

status = maintain(path=".")
if status.ok:
    result = stamp(bundle="out/bench", out="handoff/bench-review")
    print(result.receipt)
```
