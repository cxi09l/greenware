# Open a model from someone else

Keep the received folder intact, outside `programs`. Use your own initialized workspace
as the current folder. A loose Python file in a source folder runs with **your rights**.
Greenware cannot identify the origin of a file you copy there.

## Look first

For an asset you want to see, run the following command on its complete folder.
It checks the saved parts and creates fresh pictures without running the supplied Python.

```sh
greenware first_look --bundle received/bench --out reviews/bench
```

To judge the form in gray, repeat with `--clay` and a new destination such as
`--out reviews/shape`. Use the received folder as input both times. The review
folders contain game copies for `matrix`, with the original materials intact.

For code you might use, inspect the files and declared requirements. This works on
both an asset and a scene. The report is read-only unless you request a decision.

```sh
greenware trust --bundle received/bench
greenware source --program received/bench/bench.gw.py
```

Read the listed helpers and data as well as the entry point. The revision identifies
the source, entry filename and exact input digests, including package locks. It differs
from the source ID, the bundle generation and the mesh fingerprint. Import names come
from a syntax tree and can miss dynamic behavior.

## Rebuild

```sh
greenware build --program received/bench/bench.gw.py --out studies
greenware check --bundle studies/bench
```

On an unfamiliar bundle these use the local Docker image described below. Standard
SDK and MCP builds follow the same rule. A received scene and its children run under
the scene's decision. When a local scene uses a separate received asset, that asset
needs its own decision. A completed isolated run gives no permission to run it locally.

If the image is missing or the daemon is unavailable the operation stops. Keep using
the data-only copy if it meets your needs. A game-only export has no editable program.
Ask for a source bundle to make changes. For a deliberate local fork, see the
[remix guide](../src/greenware/guide/skills/greenware-remix-asset/SKILL.md).

## Allow local execution

A native grant lets the program do anything your account can do. Only use one after
review. These decisions belong to the workspace owner and are made at the command
line. Replace REVISION with the 64 characters printed by the review.

```sh
greenware trust --bundle received/bench --revision REVISION
greenware trust --bundle received/bench --revision REVISION --forget
```

The second command removes that grant. To clear all explicit grants when the
original files have gone away, remove the local `.greenware/approvals.json` in your
own workspace. A second copy held under the owner's home must agree before any grant
works. Copying the workspace to another path requires a new decision.

A direct successful `build --trust` of a verifiable received program also remembers
that exact revision in the current workspace. `check --trust` allows only that check.
Approving a scene leaves separately opened child assets unapproved. Editing received
source in place still needs explicit trust. Code you authored and already built
locally is recognized separately by source ID.

An owner may instead approve future signed revisions from one author. First verify
the public key fingerprint with that author independently. Replace KEY with the
verified fingerprint in the report. Use the second command to revoke it.

```sh
greenware trust --bundle received/bench --author KEY
greenware trust --bundle received/bench --author KEY --forget
```

A name in a credit line carries no permission. An author can supply a detached
`greenware.signature.json` beside the program. Its `public_key` and `signature`
are hex encodings of the raw Ed25519 public key and signature. The signature covers
the bytes `b"greenware-program-v1\0" + bytes.fromhex(revision)`. The fingerprint is
SHA-256 of the public key bytes. Keep private keys out of bundles and workspaces.

## Prepare dependencies explicitly

For a reviewed native program using [inline script dependencies](https://docs.astral.sh/uv/guides/scripts/),
create the script lock as the author, then inspect the adjacent `bench.gw.py.lock`.
If someone supplied a lock, review it as received. Only the first command creates a
lock. The remaining commands prepare and use that exact set.

```sh
uv lock --script programs/bench.gw.py
greenware packages --program programs/bench.gw.py --fetch
greenware build --program programs/bench.gw.py
```

Omit `--fetch` to use only cached wheels. The installer accepts PyPI wheels with
SHA-256 hashes. Local directories, alternate registries, direct URLs and building
from source are unsupported. A script that declares dependencies without a lock
uses the current environment as before. Nothing is installed during the build.
A lock pins dependencies. It gives no permission to execute them.

## Prepare Docker from the source checkout

Use Linux x86-64 with a local Docker daemon, cgroup v2 resource limits, libseccomp,
uv and the checkout's normal development environment. The verified setup uses
[rootless Docker](https://docs.docker.com/engine/security/rootless/) with CPU, memory
and task controllers. Set `DOCKER_HOST` to that daemon's local Unix socket if needed.
The runner uses an empty client configuration and does not select remote contexts.
Windows, macOS and Podman have no live runner qualification yet.

From the trusted checkout, with its Python active, prepare the base once. Prepare
an additional layer for each reviewed dependency lock you need. Use a local copy of
a reviewed script and its lock for the second command.

```sh
python scripts/prepare_runner.py --fetch
python scripts/prepare_runner.py --program programs/bench.gw.py --fetch
```

The first setup needs the pinned Python image and hashed wheels. Without `--fetch`
preparation stays offline. Re-run preparation after changing the compiler, package
lock, base image or build script. The recipe records the immutable image ID and
the worker checks its effective limits before calling any author code. The program
gets read-only inputs, a temporary output area, no network and no GPU. The ceiling
is 1.5 CPUs, 1 GiB of memory, 64 processes and 120 seconds per program. Drawing
validated asset geometry has its own five-minute deadline on the host.

Use this runner for reviewed workflows with a maintained host, Docker and kernel.
These checks cannot establish safety against every possible program or runtime defect.
