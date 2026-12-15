"""One fresh Unreal project for mixed bundles, the clean retry and an ordinary runtime copy."""
import json
import os
from pathlib import Path
import sys
import traceback
from unittest.mock import patch

import unreal

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "importers" / "greenware-unreal"))
from greenware_unreal import importer  # noqa: E402

DESTINATION = "/Game/FirstLoad"


def project():
    return sorted(str(p) for p in unreal.EditorAssetLibrary.list_assets("/Game", recursive=True, include_folder=True))


def skin(folder):
    """Move the scratch GLB after preflight. Interchange must still receive the checked skin."""
    source = folder / "figure.glb"
    moved = source.with_suffix(".held")
    check = importer.check_roles

    def detach(glbs):
        check(glbs)
        source.rename(moved)

    loaded = []
    try:
        with patch.object(importer, "check_roles", detach):
            mesh, _ = importer.import_bundle(str(folder), DESTINATION, loaded)
        return {"skeletal": isinstance(mesh, unreal.SkeletalMesh), "detached": moved.exists(), "loaded": loaded}
    finally:
        if moved.exists():
            moved.rename(source)


def run(args):
    cases = Path(args["cases"])
    result = {"engine": unreal.SystemLibrary.get_engine_version(), "before": project()}
    for case in args["bad"]:
        loaded = []
        message = "accepted"
        try:
            importer.import_bundle(str(cases / case), DESTINATION + "/good", loaded)
        except ValueError as exc:
            message = str(exc)
        result[case] = {"message": message, "loaded": loaded, "project": project()}
    for case in ("good", "runtime"):
        loaded = []
        mesh, _ = importer.import_bundle(str(cases / case), f"{DESTINATION}/{case}", loaded)
        bounds = mesh.get_bounding_box()
        result[case] = {"path": mesh.get_path_name(), "loaded": loaded, "width_cm": bounds.max.x - bounds.min.x,
                        "triangles": [mesh.get_num_triangles(i) for i in range(mesh.get_num_lods())]}
    result["skin"] = skin(Path(args["figure"]))
    return result


args = json.loads(os.environ["GREENWARE_FIRST_LOAD"])
try:
    result = run(args)
except Exception:
    result = {"error": traceback.format_exc()}
Path(args["output"]).write_text(json.dumps(result, indent=2), encoding="utf-8")
