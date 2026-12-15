"""GLB-BOUNDS in the engines: a GLB whose binary chunk is short is refused before Blender or Unreal makes anything.

With the chunk and file lengths rewritten to
agree, a cabinet with half its binary chunk imported in Blender as FINISHED, with an empty door and drawer. Here the
box's bundle gets the same damage; the reader's refusal must reach the user, and nothing may be left behind."""
import json
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

import pytest

from greenware.matrix.engines import engine_path
from greenware.matrix.run import UPROJECT
from greenware.ops.build import build

from engines.common import keep

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.engine
REFUSAL = "the binary chunk holds"


def _halve_binary_chunk(glb: Path) -> None:
    data = glb.read_bytes()
    json_len, _ = struct.unpack_from("<II", data, 12)
    at = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<II", data, at)
    keep = (bin_len // 2) // 4 * 4
    out = data[:at] + struct.pack("<II", keep, bin_type) + data[at + 8:at + 8 + keep]
    glb.write_bytes(out[:8] + struct.pack("<I", len(out)) + out[12:])


@pytest.fixture(scope="module")
def damaged() -> Path:
    base = ROOT / "out" / "glb-bounds"
    base.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="run-", dir=base))
    program = run / "programs" / "box.gw.py"
    program.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / "tests" / "programs" / "box.gw.py", program)
    bundle = Path(build(str(program), out=str(run / "out")).bundle).resolve()
    _halve_binary_chunk(bundle / "box.glb")
    return bundle


def _keep(name: str, record: dict) -> None:
    keep("glb-bounds", {name: record})


@pytest.mark.blender
def test_blender_refuses_a_short_binary_chunk_and_makes_nothing(damaged):
    out = damaged.parent / "blender.json"
    proc = subprocess.run([str(engine_path("blender")), "-b", "--factory-startup", "--python-exit-code", "1",
                           "--python", str(ROOT / "tests" / "engines" / "blender_glb_bounds.py"), "--",
                           str(ROOT), str(out), str(damaged)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert proc.returncode == 0 and out.exists(), (proc.returncode, proc.stdout[-3000:], proc.stderr[-3000:])
    r = json.loads(out.read_text(encoding="utf-8"))
    assert r["result"] is None and REFUSAL in (r["error"] or ""), r
    assert all(made == [] for made in r["made"].values()), r["made"]
    _keep("blender.json", {k: r[k] for k in ("result", "error", "made")})


@pytest.mark.unreal
def test_unreal_refuses_a_short_binary_chunk_and_makes_nothing(damaged):
    folder = damaged.parent / "unreal"
    (folder / "Content").mkdir(parents=True)
    uproject = folder / "Bounds.uproject"
    uproject.write_text(json.dumps(UPROJECT), encoding="utf-8")
    output, log = folder / "import.json", folder / "import.log"
    script = ROOT / "tests" / "engines" / "unreal_role_names.py"  # its try-import step reports any refusal
    with log.open("w", encoding="utf-8") as stream:
        cmd = [str(engine_path("unreal")), str(uproject), f"-ExecutePythonScript={script}", "-RenderOffScreen",
               "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput"]
        proc = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, timeout=900,
                              env={**os.environ, "GREENWARE_ROLE_NAMES": json.dumps(
                                  {"steps": [f"try-import:{damaged}"], "output": str(output)})})
    assert output.exists(), f"editor exited {proc.returncode} without a receipt; see {log}"
    r = json.loads(output.read_text(encoding="utf-8"))
    assert "error" not in r and proc.returncode == 0, (r, log)
    (refusal,) = r["refused"]
    assert REFUSAL in refusal["message"], refusal
    assert r["assets"] == [] and r["roles"] == {} and r["meshes"] == [], r
    _keep("unreal.json", {k: r[k] for k in ("engine", "refused", "assets", "roles", "meshes")})
