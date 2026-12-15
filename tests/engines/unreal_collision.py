"""Runs inside a fresh Unreal editor for one phase of the collision ownership test (M0-19).

GREENWARE_COLLISION holds JSON: {"phase", "bundle", "output"}. Phases: `place` imports the bundle and adds the
project's own box shape, ProjectBox, to the mesh's simple collision, then saves; `reimport` imports the bundle
again; `project-mass` sets the project's own mass (20 kg) and saves; `refuse` imports the bundle with the save
made to fail, and reports the refusal; `reopen` only reads. Each phase reports Greenware's shapes and gameplay
data as the receipt reads them, and the names of the project's own shapes.
"""
import json
import os
from pathlib import Path
import sys
import traceback
from unittest.mock import patch

import unreal

importers = Path(__file__).resolve().parents[2] / "importers"
sys.path[:0] = [str(importers / "greenware-unreal")]
from greenware_unreal import gameplay  # noqa: E402
from greenware_unreal.importer import import_bundle  # noqa: E402

args = json.loads(os.environ["GREENWARE_COLLISION"])


def report_of(sm) -> dict:
    out = gameplay.read_back(sm)
    bs = sm.get_editor_property("body_setup")
    agg = bs.get_editor_property("agg_geom")
    out["project"] = sorted(str(e.get_editor_property("name")) for k in gameplay.KINDS
                            for e in agg.get_editor_property(k) if not gameplay._ours(e))
    out["mass_tag"] = unreal.EditorAssetLibrary.get_metadata_tag(sm, gameplay.MASS_TAG)
    return out


report = {"phase": args["phase"], "pid": os.getpid(), "refused": None}
try:
    side = json.loads(next(Path(args["bundle"]).glob("*.gw.json")).read_text(encoding="utf-8"))
    path = f"/Game/Greenware/Assets/{side['asset']}/{side['asset']}"
    phase = args["phase"]
    if phase in ("place", "reimport"):
        sm, _ = import_bundle(args["bundle"])
        if phase == "place":
            bs = sm.get_editor_property("body_setup")
            agg = bs.get_editor_property("agg_geom")
            mine = unreal.KBoxElem()
            mine.set_editor_property("name", "ProjectBox")
            for k in ("x", "y", "z"):
                mine.set_editor_property(k, 5.0)
            agg.set_editor_property("box_elems", list(agg.get_editor_property("box_elems")) + [mine])
            bs.set_editor_property("agg_geom", agg)
            assert unreal.EditorAssetLibrary.save_loaded_asset(sm, only_if_is_dirty=False)
    elif phase == "project-mass":
        sm = unreal.EditorAssetLibrary.load_asset(path)
        bs = sm.get_editor_property("body_setup")
        di = bs.get_editor_property("default_instance")
        di.set_editor_property("override_mass", True)
        di.set_editor_property("mass_in_kg_override", 20.0)
        bs.set_editor_property("default_instance", di)
        assert unreal.EditorAssetLibrary.save_loaded_asset(sm, only_if_is_dirty=False)
    elif phase == "refuse":
        report["before"] = report_of(unreal.EditorAssetLibrary.load_asset(path))
        try:
            with patch("greenware_unreal.importer._save_mesh", side_effect=OSError("simulated write failure")):
                import_bundle(args["bundle"])
        except OSError as e:
            report["refused"] = str(e)
    report.update(report_of(unreal.EditorAssetLibrary.load_asset(path)))
except Exception:  # noqa: BLE001
    report["error"] = traceback.format_exc().splitlines()[-1]
Path(args["output"]).write_text(json.dumps(report, indent=2), encoding="utf-8")
