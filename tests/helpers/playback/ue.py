"""Read posed positions from Unreal's own component using GreenwareSkinProbe."""
import json
import os
from pathlib import Path
import sys
import uuid

import unreal

sys.path.insert(0, str(Path(__file__).parent))
from greenware_unreal.importer import animation_clips, import_bundle, place_character


def points(component, t):
    component.set_position(t, False)
    return [[v.x / 100, -v.y / 100, v.z / 100]
            for v in unreal.GreenwareSkinProbeLibrary.read_skin_vertices(component)]


folder = Path(json.loads(os.environ["GREENWARE_UNREAL_ARGS"])["out"])
result = {}
for bits in ("8", "16"):
    dest = "/Game/Greenware/PrecisePlayback" + bits + "/" + uuid.uuid4().hex
    skm, metadata = import_bundle(str(folder / bits), destination=dest)
    reused, _ = import_bundle(str(folder / bits), destination=dest)
    if reused.get_path_name() != skm.get_path_name():
        raise RuntimeError("Repeated import did not preserve the original skeletal mesh")
    actor, body, slots = place_character(skm)
    clips = animation_clips(skm)
    row = {}
    for name in ("bend", "lift"):
        body.play_animation(clips[name], False)
        body.stop()
        if name == "bend":
            row["rest"] = points(body, 0.)
        row[name] = [points(body, t) for t in (.25, .5)]
    result[bits] = row
    if bits == "16":
        # Simulate a previously saved action using another project's settings.
        # The mesh and the diagnostic sweep are intact. Reuse still has to fail.
        lift = clips["lift"]
        other = unreal.load_asset("/Engine/Animation/DefaultAnimBoneCompressionSettings")
        if not other:
            raise RuntimeError("Expected Unreal default compression settings")
        lift.set_editor_property("bone_compression_settings", other)
        if not unreal.EditorAssetLibrary.save_loaded_asset(lift):
            raise RuntimeError("Could not save the changed action")
        try:
            import_bundle(str(folder / bits), destination=dest)
        except ValueError as error:
            if "occupied" not in str(error):
                raise
        else:
            raise RuntimeError("A stale authored action was silently reused")
        if lift.get_editor_property("bone_compression_settings") != other:
            raise RuntimeError("A changed action was overwritten")
(folder / "unreal.json").write_text(json.dumps(result))
