"""Rebuilding a scene always tells the caller what was kept, without scanning outside the scene."""
from greenware.ops.scene import _retained


def test_only_top_level_entries_outside_the_current_work_are_reported(tmp_path):
    folder = tmp_path.resolve()
    for name in ("placed", "lamp", "inputs", "empty"):
        (folder / "assets" / name).mkdir(parents=True)
    for name in ("placed/mesh.glb", "lamp/notes", "inputs/brick.py"):
        (folder / "assets" / name).write_text("kept")
    other = folder / "assets/lamp/artist"
    other.mkdir()
    (other / "other.txt").write_text("mine")
    current = {"assets/placed/mesh.glb": b"", "assets/inputs/brick.py": b""}
    assert _retained(folder, current) == {"assets/lamp": ["assets/lamp/artist", "assets/lamp/notes"]}
    assert (other / "other.txt").read_text() == "mine"
