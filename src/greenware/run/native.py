"""Run a person's own program natively: a child process of this Python, which has Greenware.

Proposal for M0: the program sees this environment's packages. Installing each program's declared
packages through uv comes with the container runner in M1.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from greenware.errors import GreenwareError
from greenware.scratch import scratch_directory

TIMEOUT_S = 300


_PLAIN = ("give each value in params as text, a number, True or False, None, or a list or dict of those, "
          "as the program's PARAMS holds it")


def _plain(value):
    """A value JSON has no form for, in its plain form: NumPy's numbers and arrays, and any mapping."""
    import collections.abc

    import numpy as np

    if isinstance(value, (np.generic, np.ndarray)):
        return value.tolist()
    if isinstance(value, collections.abc.Mapping):
        return dict(value)
    raise TypeError(type(value).__name__)


def _sent(params) -> str:
    """params as the program's process is given them: JSON. A value with no JSON form is refused by its name; the SDK
    alone can send one, since the command line and MCP carry JSON already."""
    from greenware.record.plain import plain_fault

    try:
        sent = json.dumps(dict(params), default=_plain)
        given = json.loads(sent)
    except (TypeError, ValueError):
        pass
    except RecursionError:
        raise GreenwareError("BAD_ARGUMENT", "params is nested too deep", _PLAIN) from None
    else:
        for name, value in given.items():
            if fault := plain_fault(name, finite=False) or plain_fault(value, finite=False):
                raise GreenwareError("BAD_ARGUMENT", f"params gives {name!r} a value that {fault}",
                                     f"give {name!r} a simpler value, as the program's PARAMS holds it")
        return sent
    from greenware.ops.table import _shown

    for name, value in dict(params).items():
        if not isinstance(name, str):
            raise GreenwareError("BAD_ARGUMENT", f"params has the name {_shown(name)}, which is not text",
                                 "name each value in params as the program's PARAMS names it, in text") from None
        try:
            json.dumps(value, default=_plain)
        except (TypeError, ValueError):
            raise GreenwareError("BAD_ARGUMENT", f"params gives {name!r} as {_shown(value)}, which a program's "
                                 "PARAMS cannot hold", _PLAIN) from None
    raise GreenwareError("BAD_ARGUMENT", "params cannot be sent to the program", _PLAIN)


def run_program(program: Path, params: dict, *, packages: Path | None = None) -> dict:
    sent = _sent(params)
    with scratch_directory(prefix="gw-run-", program=program) as tmp:
        given, out = Path(tmp) / "params.json", Path(tmp) / "record.json"
        given.write_text(sent, encoding="utf-8")  # a file: Windows takes no command longer than 32,767 characters
        env = {**os.environ, "PYTHONHASHSEED": "0", "PYTHONDONTWRITEBYTECODE": "1"}
        if packages is not None:
            env["PYTHONPATH"] = os.pathsep.join([str(packages), *filter(None, [env.get("PYTHONPATH")])])
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "greenware.run.child", str(program), str(given), str(out)],
                capture_output=True, text=True, timeout=TIMEOUT_S, env=env, cwd=program.parent,
            )
        except subprocess.TimeoutExpired:
            if out.with_suffix(".functions").exists():  # M2-06: drawing for its functions runs in this time too
                raise GreenwareError("PROGRAM_TIMEOUT", f"the program ran longer than {TIMEOUT_S} s, and that time "
                                     "includes drawing every part whose colours or values come from a function, at "
                                     "each level, and calling the function", "give fewer parts a function, or make "
                                     "the function cheaper; a constant in values= costs nothing here")
            raise GreenwareError("PROGRAM_TIMEOUT", f"the program ran longer than {TIMEOUT_S} s",
                                 "make the program faster, or build fewer parts")
        if not out.exists():
            tail = (proc.stderr or "").strip().splitlines()[-1:] or ["no output"]
            raise GreenwareError("PROGRAM_CRASHED", f"the program stopped: {tail[0][:300]}",
                                 "run the program with python to see the full error")
        result = json.loads(out.read_text(encoding="utf-8"))
        bin_path = out.with_suffix(".bin")
        binary = None
        if bin_path.is_file():
            from greenware.record.limits import LIMITS

            with bin_path.open("rb") as stream:
                binary = stream.read(LIMITS["binary_bytes"] + 1)
            if len(binary) > LIMITS["binary_bytes"]:
                raise GreenwareError("BAD_RECORD", "binary parts exceed the file size limit", "use fewer mesh vertices")
    if "error" in result:
        e = result["error"]
        # The child writes a step for every refusal (run/child.py); the general one stands in should one be blank.
        raise GreenwareError(e["code"], e["message"], e.get("next") or "change the program as the message says, then build again")
    ok = result["ok"]
    if binary is not None:
        ok["_binary"] = binary
    return ok
