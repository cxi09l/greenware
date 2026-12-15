"""M2-08: a deeper matrix. Each engine reports the names it ends up with (nodes, material slots, attachment points,
colliders), asked from inside it, and draws the review sheet's side views with the sheet's camera and sun; the
matrix compares both with the bundle and the sheet.

- The whole test set (tests/programs) through each engine: every name as the sidecar has it, and every view within
  the allowed difference. Each engine's spread is kept as a short table (out/evidence/M2-08/spread.md), which determines the allowed difference.
- The see-through box that passed on 10 December 2026 while its sheet was wrong fails when that fault is planted
  again, for the test only, in the sheet's own drawing.
- A name fault planted inside the engine (a renamed node, a dropped attachment point) fails, in every engine (in
  Unreal the renamed node alone): a copy of the importers with one line changed, chosen through GREENWARE_IMPORTERS.
- Unreal keeps a slot a revision dropped, drawn by nothing: the matrix passes and names it.
- roles= goes through the CLI and a real MCP server into a real comparison (Blender).
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from engines.common import RUN_EVIDENCE, keep
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine
ENGINES = ["unreal", "unity", "godot", "blender", "three"]
PROGRAMS = Path(__file__).resolve().parents[1] / "programs"
PANES = Path(__file__).resolve().parents[1] / "fixtures" / "deeper_matrix" / "panes.gw.py"
IMPORTERS = Path(__file__).resolve().parents[2] / "importers"


def _each(engines=ENGINES):
    return [pytest.param(e, marks=getattr(pytest.mark, e)) for e in engines]


def _row(asset: str, report: dict) -> dict:
    """One line of the spread table: each measure's worst over the three views, and the whole picture check."""
    pictures = report["checks"].get("pictures") or {}
    names = report["checks"].get("names") or {}

    def worst(key):
        w = pictures.get(key) or {}
        return {"value": w.get("value"), "part": w.get("part"), "view": w.get("view")}

    return {"asset": asset, "ok": report["ok"], "outline": pictures.get("worst_outline"),
            "outline_view": max(pictures.get("views", {}).items(), key=lambda kv: kv[1]["outline"],
                                default=(None, None))[0],
            "cover": worst("worst_cover"), "colour": worst("worst_colour"), "hue": worst("worst_hue"),
            "see_through": worst("worst_see_through"), "light_gain": pictures.get("light_gain"),
            "darkest": worst("darkest"), "brightest": worst("brightest"),
            "left_out": pictures.get("left_out"),
            "names_checked": names.get("checked"), "names_not_reported": names.get("not_reported"),
            "unused_slots": names.get("unused_slots"),
            "mismatches": report["mismatches"], "timing_s": report.get("timing_s"), "pictures": pictures}


def _table() -> str:
    """Every engine's spread kept so far, as one short table: per engine, each measure's worst over the test set,
    with the asset, part and view it was on, and the outline's median."""
    lines = ["| engine | assets | outline worst (median) | parts' cover worst | colour worst (of 255) | hue worst "
             "| parts' brightness | see-through worst | light gain |",
             "|---|---|---|---|---|---|---|---|---|"]
    for engine in ENGINES:
        f = RUN_EVIDENCE / "M2-08" / f"spread-{engine}.json"
        if not f.is_file():
            continue
        rows = [r for r in json.loads(f.read_text(encoding="utf-8")) if r["outline"] is not None]
        if not rows or "darkest" not in rows[0]:
            continue
        o = sorted(rows, key=lambda r: r["outline"])

        def cell(key, pick, form):
            found = [r for r in rows if r[key]["value"] is not None]
            if not found:
                return "-"
            r = pick(found, key=lambda r: r[key]["value"])
            return f"{form.format(r[key]['value'])} {r['asset']} {r[key]['part']} ({r[key]['view']})"

        gains = [g for r in rows if r["light_gain"] for g in r["light_gain"]]
        lines.append(f"| {engine} | {len(rows)} | {o[-1]['outline']:.2%} {o[-1]['asset']} {o[-1]['outline_view']} "
                     f"({o[len(o) // 2]['outline']:.2%}) | {cell('cover', min, '{:.0%}')} | "
                     f"{cell('colour', max, '{:g}')} | {cell('hue', max, '{:.0f} deg')} | "
                     f"{cell('darkest', min, '{:.2f}')} to {cell('brightest', max, '{:.2f}')} | "
                     f"{cell('see_through', max, '{:.0%}')} | "
                     + (f"{min(gains):g} to {max(gains):g} |" if gains else "- |"))
    return "\n".join(lines) + "\n"


def _kept(engine: str, built: dict) -> None:
    """The bundle and this engine's matrix folder, kept untracked (out/evidence/M2-08/set/<engine>/<asset>), so the
    measures can be read again without the engine (never under evidence/)."""
    kept = RUN_EVIDENCE / "M2-08" / "set" / engine / built["asset"]
    shutil.rmtree(kept, ignore_errors=True)
    shutil.copytree(Path(built["bundle"]) if Path(built["bundle"]).is_absolute() else Path.cwd() / built["bundle"],
                    kept)


@pytest.mark.parametrize("engine", _each())
def test_the_whole_test_set_names_and_pictures(workspace, monkeypatch, engine):
    from greenware.matrix import run

    monkeypatch.setitem(run.TIMEOUTS, engine, min(run.TIMEOUTS[engine], 900))  # at most 15 minutes an asset
    rows, failed = [], []
    for program in sorted(PROGRAMS.glob("*.gw.py")):
        built = sdk("build", program=f"programs/{program.name}")
        assert "error" not in built, built
        result = sdk("matrix", bundle=built["bundle"], engines=[engine])
        (report,) = result["engines"]
        assert report["error"] is None, (program.name, report["error"])
        rows.append(_row(built["asset"], report))
        names = report["checks"]["names"]
        assert "not_reported" not in names or set(names["not_reported"]) <= {"nodes", "slots", "attachments",
                                                                             "colliders"}, names
        assert set(names["checked"]) | set(names.get("not_reported", {})) == {"nodes", "slots", "attachments",
                                                                               "colliders"}, names
        assert set(report["checks"]["pictures"].get("views", {})) == {"front", "right", "top"}, report["checks"]
        if not report["ok"]:
            failed.append((built["asset"], report["mismatches"]))
        _kept(engine, built)
        if program.name in ("rifle.gw.py", "mallotus.gw.py", "character.gw.py", "building.gw.py"):
            folder = Path(report["receipt"]).parent
            keep("M2-08", {f"{built['asset']}.{engine}.{view}.png": folder / f"sheet-{view}.png"
                           for view in ("front", "right", "top")})
    (RUN_EVIDENCE / "M2-08").mkdir(parents=True, exist_ok=True)
    (RUN_EVIDENCE / "M2-08" / f"spread-{engine}.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    (RUN_EVIDENCE / "M2-08" / "spread.md").write_text(_table(), encoding="utf-8")
    assert not failed, failed


@pytest.mark.parametrize("engine", _each())
def test_the_see_through_box_fails_when_the_sheet_draws_it_solid(workspace, monkeypatch, engine):
    from greenware.view import scene

    program = workspace / "programs" / "panes.gw.py"
    shutil.copyfile(PANES, program)
    built = sdk("build", program="programs/panes.gw.py")
    honest = sdk("matrix", bundle=built["bundle"], engines=[engine])
    (report,) = honest["engines"]
    assert report["ok"], report["mismatches"]
    _kept(engine, built)  # the honest pictures, beside the test set's, for reading again without the engine
    # The fault of 10 December, planted for this test alone: the sheet draws a BLEND material as if it were solid.
    monkeypatch.setattr(scene, "SEE_THROUGH", -1.0)
    planted = sdk("matrix", bundle=built["bundle"], engines=[engine])
    (bad,) = planted["engines"]
    assert not planted["ok"] and not bad["ok"]
    pictures = [m for m in bad["mismatches"] if m.startswith("pictures:")]
    assert pictures and any("shell" in m for m in pictures), bad["mismatches"]
    assert [m for m in bad["mismatches"] if not m.startswith("pictures:")] == [], "only the pictures differ"
    keep("M2-08", {f"panes.{engine}.planted.json": planted, f"panes.{engine}.honest.json": honest})


def _planted_importers(tmp_path: Path, file: str, old: str, new: str) -> Path:
    copy = tmp_path / "importers"
    shutil.copytree(IMPORTERS, copy)
    target = copy / file
    text = target.read_text(encoding="utf-8")
    assert text.count(old) == 1, old
    target.write_text(text.replace(old, new), encoding="utf-8")
    return copy


# One line changed in each engine's receipt run, right after the import: the engine itself then holds a renamed node
# and has lost an attachment point.
NAME_FAULTS = {
    "blender": ("greenware-blender/receipt.py", "    coll = import_bundle(bundle, loaded)\n",
                "    coll = import_bundle(bundle, loaded)\n"
                "    bpy.data.objects['bolt'].name = 'bolt_renamed'\n"
                "    bpy.data.objects.remove(bpy.data.objects['socket_muzzle'])\n"),
    "three": ("greenware-three/receipt.html",
              "  const root = await loadBundle(bundleUrl, q.get(\"sidecar\"), { roles });\n",
              "  const root = await loadBundle(bundleUrl, q.get(\"sidecar\"), { roles });\n"
              "  root.traverse((o) => { if (o.name === \"bolt\") o.name = \"bolt_renamed\"; });\n"
              "  { const s = root.getObjectByName(\"socket_muzzle\"); s.parent.remove(s); }\n"),
    "godot": ("greenware-godot/receipt.gd", "\troot.add_child(node)\n\t_node = node\n",
              "\troot.add_child(node)\n\t_node = node\n"
              "\tfor n in node.find_children(\"bolt\", \"\", true, false):\n\t\tn.name = \"bolt_renamed\"\n"
              "\tfor n in node.find_children(\"socket_muzzle\", \"\", true, false):\n\t\tn.get_parent().remove_child(n)\n"
              "\t\tn.free()\n"),
    "unity": ("greenware-unity/Editor/MatrixReceipt.cs",
              "            var root = await GreenwareBundle.Import(bundle, sidecar);\n",
              "            var root = await GreenwareBundle.Import(bundle, sidecar);\n"
              "            foreach (var t in root.GetComponentsInChildren<Transform>(true).Where(t => t.name == \"bolt\")"
              ".ToList()) t.name = \"bolt_renamed\";\n"
              "            foreach (var t in root.GetComponentsInChildren<Transform>(true).Where(t => t.name == "
              "\"socket_muzzle\").ToList()) UnityEngine.Object.DestroyImmediate(t.gameObject);\n"),
    # Unreal: the placed actor's component renamed. Its sockets live on the shared project's mesh asset, so none is
    # removed here: that would change the shared project beyond this run.
    "unreal": ("greenware-unreal/receipt.py",
               "            placed = actors.spawn_actor_from_object(sm, unreal.Vector(0, 0, 0))\n"
               "            self.receipt = read_back_assembly(placed, sidecar)\n",
               "            placed = actors.spawn_actor_from_object(sm, unreal.Vector(0, 0, 0))\n"
               "            for c in placed.get_components_by_class(unreal.StaticMeshComponent):\n"
               "                if c.get_name() == 'bolt':\n"
               "                    c.rename('bolt_renamed')\n"
               "            self.receipt = read_back_assembly(placed, sidecar)\n"),
}


@pytest.mark.parametrize("engine", _each())
def test_a_renamed_node_and_a_dropped_attachment_point_fail(workspace, tmp_path, monkeypatch, engine):
    built = sdk("build", program="programs/rifle.gw.py")
    monkeypatch.setenv("GREENWARE_IMPORTERS", str(_planted_importers(tmp_path, *NAME_FAULTS[engine])))
    result = sdk("matrix", bundle=built["bundle"], engines=[engine])
    (report,) = result["engines"]
    assert report["error"] is None, report["error"]
    assert not result["ok"]
    names = [m for m in report["mismatches"] if m.startswith("names:")]
    assert f"names: node 'bolt' is called 'bolt_renamed' in {engine} (renamed)" in names, report["mismatches"]
    if engine != "unreal":  # see NAME_FAULTS
        assert f"names: attachment point 'socket_muzzle' is missing from {engine}" in names, report["mismatches"]
    keep("M2-08", {f"rifle.{engine}.name-fault.json": result})


REVISED = '''from greenware import Asset, box


def build(p):
    a = Asset("m208_revised")
    a.material("wood", base_color=(0.6, 0.4, 0.2, 1.0), roughness=0.8)
    a.material("paint", base_color=(0.1, 0.3, 0.8, 1.0), roughness=0.5)
    a.part(box(0.4, 0.4, 0.4, at=(0, 0, 0.2)), group="body", material="wood")
    a.part(box(0.1, 0.1, 0.1, at=(0, 0, 0.45)), group="knob", material={material})
    return a
'''


@pytest.mark.unreal
def test_a_slot_kept_from_an_earlier_revision_is_named_not_failed_in_unreal(workspace):
    """Unreal's importer keeps a mesh's slot indices across revisions on purpose (f46086e0), so a material a revision
    drops stays on the mesh as a slot nothing draws. The matrix passes and names the kept slot."""
    program = workspace / "programs" / "m208_revised.gw.py"
    program.write_text(REVISED.format(material='"paint"'), encoding="utf-8")
    first = sdk("build", program="programs/m208_revised.gw.py")
    before = sdk("matrix", bundle=first["bundle"], engines=["unreal"])
    assert before["ok"], before["engines"][0]["mismatches"]
    program.write_text(REVISED.format(material='"wood"'), encoding="utf-8")  # the revision drops "paint"
    second = sdk("build", program="programs/m208_revised.gw.py")
    after = sdk("matrix", bundle=second["bundle"], engines=["unreal"])
    (report,) = after["engines"]
    assert after["ok"], report["mismatches"]
    assert report["checks"]["names"]["unused_slots"] == ["paint"], report["checks"]["names"]
    keep("M2-08", {"m208_revised.unreal.json": after})


@pytest.mark.blender
def test_roles_go_through_the_cli_and_a_real_mcp_server_into_a_comparison(workspace):
    """matrix's roles= (a proposal), as an author's agent sends it: on the command line, and to a greenware mcp
    server over its standard input and output. Blender is given a role list naming a material its project does
    not have; the comparison must say so, by the list's own name, on both routes."""
    import subprocess
    import sys

    from helpers.three_ways import cli

    built = sdk("build", program="programs/box.gw.py")
    roles = {"wood": "GwM208NoSuchMaterial"}
    said = cli("matrix", bundle=built["bundle"], engines=["blender"], roles=roles)
    (report,) = said["engines"]
    assert report["error"] is None, report["error"]
    assert any(m.startswith("bound materials:") and "'GwM208NoSuchMaterial'" in m for m in report["mismatches"]), \
        report["mismatches"]

    server = subprocess.Popen([sys.executable, "-m", "greenware", "mcp"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
    try:
        def send(message):
            server.stdin.write(json.dumps(message) + "\n")
            server.stdin.flush()

        def answer(number):
            while True:
                line = server.stdout.readline()
                assert line, "the server closed"
                message = json.loads(line)
                if message.get("id") == number:
                    return message

        send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                         "clientInfo": {"name": "test", "version": "0"}}})
        answer(1)
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
              "params": {"name": "matrix",
                         "arguments": {"bundle": built["bundle"], "engines": ["blender"], "roles": roles}}})
        result = answer(2)["result"]
    finally:
        server.stdin.close()
        server.wait(60)
    assert "structuredContent" not in result, "no tool sends structured content"
    body = json.loads(next(c["text"] for c in result["content"] if c.get("type") == "text"))
    (report,) = body["engines"]
    assert report["error"] is None, report["error"]
    assert any(m.startswith("bound materials:") and "'GwM208NoSuchMaterial'" in m for m in report["mismatches"]), \
        report["mismatches"]
    keep("M2-08", {"box.blender.roles-cli.json": said, "box.blender.roles-mcp.json": body})
