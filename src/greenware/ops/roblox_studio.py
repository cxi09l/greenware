"""Run the generated Luau in a fresh local place and collect Studio's own script output."""
from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import tempfile

from greenware.errors import GreenwareError


RECEIPT_TAG = "GREENWARE_ROBLOX_RECEIPT "


def _read_receipt(log: Path) -> dict:
    if not log.is_file():
        raise GreenwareError("ENGINE_FAILED", "Studio did not write script output",
                             "complete Studio sign-in and retry")
    # Studio echoes the complete script, including its print call. Only actual print output
    # starts with the tag. Repeated output is ambiguous, even if both lines are valid JSON.
    with log.open(encoding="utf-8-sig", errors="replace") as stream:
        tagged = [line[len(RECEIPT_TAG):] for line in stream if line.startswith(RECEIPT_TAG)]
    if len(tagged) != 1:
        raise GreenwareError("ENGINE_FAILED", f"Studio printed {len(tagged)} native receipts, expected one",
                             "run the generated script in a blank local place and inspect Studio Output")
    try:
        receipt = json.loads(tagged[0])
    except ValueError as error:
        raise GreenwareError("ENGINE_FAILED", "Studio printed a malformed JSON receipt",
                             "inspect the generated script's output in Studio") from error
    if not isinstance(receipt, dict) or receipt.get("schema") != "greenware-roblox-receipt-1":
        raise GreenwareError("ENGINE_FAILED", "Studio returned an unknown receipt format",
                             "prepare the script again and retry")
    return receipt


def run_studio(studio: Path, script: Path, timeout: float = 120) -> dict:
    """Execute a trusted script on the local disk. The private place and log last for this run."""
    if not studio.is_file() or not script.is_file():
        raise GreenwareError("ENGINE_FAILED", "the Studio executable or the generated script is missing",
                             "check the Studio executable and prepare the bundle again")
    if not math.isfinite(timeout) or timeout <= 0:
        raise GreenwareError("ENGINE_FAILED", "the Studio timeout must be positive and finite",
                             "give a positive timeout in seconds")
    try:
        with tempfile.TemporaryDirectory(prefix="greenware-studio-") as temp:
            scratch = Path(temp)
            place, log = scratch / "preview.rbxlx", scratch / "script.log"
            place.write_text('<roblox version="4"><Item class="Workspace" referent="RBX1">'
                             '<Properties/></Item></roblox>', encoding="utf-8")
            command = [str(studio.resolve()), "--task", "RunScript", "--localPlaceFile", str(place),
                       "--runScriptFile", str(script.resolve()), "--outputFile", str(log), "--quitAfterExecution"]
            # Studio's Windows helpers can outlive the editor and lock their inherited working directory.
            # All three files have absolute paths, so give those helpers a stable working directory.
            process = subprocess.run(command, cwd=scratch.parent, timeout=timeout, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
            if process.returncode != 0:
                raise GreenwareError("ENGINE_FAILED", f"Studio exited {process.returncode}",
                                     "check Studio sign-in and run the generated script in a blank local place")
            return _read_receipt(log)
    except subprocess.TimeoutExpired as error:
        raise GreenwareError("ENGINE_TIMEOUT", f"Studio did not finish within {timeout:g} seconds",
                             "complete Studio sign-in if prompted, then retry") from error
    except OSError as error:
        raise GreenwareError("ENGINE_FAILED", "could not run Studio or read its script output",
                             "check the executable and local scratch folder permissions") from error
