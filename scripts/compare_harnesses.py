"""Try the same Greenware brief through installed clients and two Python harnesses.

Use a fresh output directory. By default only local, deterministic models are used.
An optional Pydantic AI provider is for an owner-authorized run and can send the
brief, tool definitions, outputs and model images to that provider.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import greenware
from comparison.brief import PROGRAM, Trial
from comparison.clients import installed
from comparison.reference import direct, reference

CLIENTS = ("codex", "claude-code", "opencode", "python-mcp", "pydantic-ai")


def run(name, folder, probe, model):
    # Outside the checkout so clients cannot discover the real project's settings.
    with TemporaryDirectory(prefix="gw-client-") as tmp:
        ws = Path(tmp) / "trailstop"
        greenware.init(path=str(ws), harness=name if name in CLIENTS[:3] else None)
        shutil.copyfile(PROGRAM, ws / "programs/bench.gw.py")
        trial = Trial(name, ws, probe=probe)
        try:
            if name == "python-mcp":
                asyncio.run(direct(trial))
            elif name == "pydantic-ai":
                asyncio.run(reference(trial, model))
            else:
                installed(trial)
        except Exception as exc:
            # No raw messages or model-provider errors in shareable results.
            trial.issue = f"{name} could not finish ({type(exc).__name__})"
        row = trial.report()
        if (bundle := ws / "out/bench").is_dir():
            shutil.copytree(bundle, folder / "bench")
        row["brief"] = trial.brief
        return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--clients", choices=CLIENTS, nargs="+", default=CLIENTS)
    parser.add_argument("--probe", action="store_true", help="check discovery without drawing the bench")
    parser.add_argument("--provider-model", help="owner-run Pydantic AI provider:model, can send results off this PC")
    args = parser.parse_args()
    if args.provider_model and (args.clients != ["pydantic-ai"] or not re.fullmatch(
            r"[a-z0-9_-]+:[A-Za-z0-9._/-]+", args.provider_model)):
        parser.error("Use --clients pydantic-ai and --provider-model provider:model for a provider run.")
    if args.out.exists():
        parser.error("Use an unused --out directory to keep each comparison separate.")
    args.out.mkdir(parents=True)
    lines = [
        "| Client | Model | Tools offered | Requests | Startup reads | Replies | Checked at | Exact sheet | Outcome |",
        "|---|---|---:|---:|---:|---:|---|---|---|",
    ]
    rows = []
    for name in dict.fromkeys(args.clients):
        folder = args.out / name
        folder.mkdir()
        row = run(name, folder, args.probe, args.provider_model)
        rows.append(row)
        if row["glb_sha256"] and any(other["glb_sha256"] not in (None, row["glb_sha256"]) for other in rows):
            row["errors"].append("GLB differs between clients")
        (folder / "report.json").write_text(json.dumps(row, indent=2) + "\n", encoding="utf-8")
        sheet = "unmeasured" if args.probe else "yes" if row["exact_sheet"] else "no"
        outcome = ", ".join(row["errors"]) or "passed"
        lines.append(f"| {name} | {row['model']} | {len(row['tools'])} | {row['requests']} | "
                     f"{row['startup_reads']} | {len(row['returned'])} | {row['boundary']} | {sheet} | {outcome} |")
        print(lines[-1], flush=True)
        (args.out / "results.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
        (args.out / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return int(any(row["errors"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
