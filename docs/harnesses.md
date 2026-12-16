# Compare Greenware clients

Use this when one agent can build an asset and another misses a tool or a picture.
The comparison creates a fresh [workspace](workspaces.md) per client. It uses the
[bench](../examples/trailstop/bench.gw.py) as a shared input. Run it from the
source checkout. Ordinary modeling does not need this dependency group.

## Launch a headless client

1. Run a harmless shell or MCP round trip in the intended client. Check the tool result,
   including stderr and the command status. A failed shell launch is a client failure.
2. Follow [workspace preflight](workspaces.md#before-an-unattended-run) in that same
   environment. A host-side success alone cannot prove the client's access.
3. For an unattended client, grant only the reviewed project and necessary program
   invocations. Workspace trust, permission to launch a shell and trust in received
   Python are separate decisions. Keep the client sandbox enabled.
4. Reserve the drawing queue for render work. Keep setup, source review and reading
   existing results outside it. Record queue waits separately. For a client that cannot
   wrap individual calls, hold a shared slot for the drawing session.
5. Check the delivered source, GLB, generations, active history and limits against the
   brief. Require a preview from the current build. Record any human intervention.
   Keep raw client logs private.

In a checkout, try `python scripts/one_at_a_time.py --probe` from the client.
This tests creating a ticket, not the ability to render. If the sandbox blocks it,
queue the drawing session from the host and run ordinary commands inside it.
Keep one machine-wide queue. Otherwise let CLI agents use the workspace interpreter with
`python scripts/one_at_a_time.py --greenware <operation> ...`. Use the absolute
script path if the agent runs elsewhere. Discovery, source inspection and workspace
checks can run while a drawing job is waiting. Each build or picture holds a shared
place only for that command. Matrix and editor calls stay exclusive. Never wrap the
same call twice. Keep stdout for JSON and stderr for queue messages.

On Windows, Antigravity can restrict writes to the folder it started in. We saw
the same `workspace --probe` command succeed after starting in an isolated parent
and entering `studio`, then fail when starting directly in `studio`. For your own
reviewed code, start the client in a dedicated folder containing only this job's
environment, project and private state. Work inside the project. Repeat the probe
in each new session before building. Never widen access to your home folder or
give unreviewed programs write access to a trusted build record.

## Start with discovery

**Windows · PowerShell 7**

```powershell
uv sync --locked --group compare
. ./.venv/Scripts/Activate.ps1
python scripts/compare_harnesses.py --probe --out out/client-discovery
```

**macOS · zsh** and **Linux · bash**

```sh
uv sync --locked --group compare
source .venv/bin/activate
python scripts/compare_harnesses.py --probe --out out/client-discovery
```

`--probe` asks for `api:asset` without drawing. It reports the tools offered on the
request, including any client tools. It counts startup reads and verifies the returned
entry. The report names the operation without saving the entry. It leaves
image delivery unmeasured. To try only the Python clients, add
`--clients python-mcp pydantic-ai`. Supply a fresh output folder each time.

## Run the modeling brief

In the activated environment on any system, run

```sh
python scripts/one_at_a_time.py python scripts/compare_harnesses.py --out out/client-builds
```

The fixed brief asks for a 1.8 m bench with a blue frame, a measurement and a rebuild
check. Each client must return all three results for the same bundle generation.
The comparison reads the delivered image bytes, the saved recipe and the GLB. It verifies
the width and compares GLB digests across clients. A missing tool or image, a partial
reply, stale generation or differing geometry fails the command.

| `--clients` name | What runs | Where image delivery is observed |
|---|---|---|
| `codex` | Installed Codex CLI | Local model request |
| `claude-code` | Installed Claude Code CLI | Local model request |
| `opencode` | Installed OpenCode CLI | Local model request |
| `python-mcp` | Direct FastMCP client | MCP reply |
| `pydantic-ai` | Pydantic AI with a local FunctionModel | Model input after the adapter |

The three CLI checks use temporary profiles, the client's Greenware setup and a local
model endpoint. The default comparison uses deterministic calls. It can establish
which bytes arrive. It cannot establish how well a human or model understood a picture.

## Read a result

Open `results.md` for the table, `results.json` for structured results and
`<client>/report.json` for the tools, calls, returned operations, generations and hashes.
When a build wrote a model, inspect `<client>/bench/sheet.png` and its geometry.

1. If a tool is absent, inspect the workspace root, the selected targets and client
   configuration. Confirm discovery first. Extra client tools can change the count.
2. If the reply is missing, inspect the operation and generation. An output file by
   itself cannot establish that an agent received the result.
3. If the image is absent, check the reported observation point and whether the client
   supports image parts. Compare the same brief with `python-mcp` or `pydantic-ai`.
4. If the geometry differs, compare the saved parameters and fingerprints, then use
   [the asset checks](authoring.md) to reproduce the difference.

## Optional owner-run provider comparison

The local comparison needs no provider credentials. A separate run accepts
`--clients pydantic-ai --provider-model provider:model` for a configured provider.
Only the owner selects a paid model and supplies credentials through that provider's
normal setup. The provider may need its own optional Python adapter. The brief,
tool definitions, results and images may leave this computer. Obtain explicit
permission for that transfer and cost before using this option. Keep credentials
out of commands, reports and source control.

That route permits the brief's exact tool arguments, with limits of eight model
requests and six tool calls. Its image check is at the provider adapter's input.
The provider's final processing and interpretation remain unknown.

See the [comparison script](../scripts/compare_harnesses.py), [reference client](../scripts/comparison/reference.py)
and [maintainer instructions](../scripts/compare-harnesses/SKILL.md).
