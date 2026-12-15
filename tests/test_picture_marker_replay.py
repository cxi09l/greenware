"""Attachment selections survive saving and replaying without changing old camera styles."""
from __future__ import annotations

import json
from pathlib import Path

import greenware
import pytest
from helpers.three_ways import three_ways


CAMERA = {"eye": [0, -3, 1], "target": [0, 0, .5], "ortho_height": 2}
PROGRAM = """from greenware import Asset, box

def build(p):
    asset = Asset("marker_box")
    body = asset.part(box(1, 1, 1), group="body", material="wood")
    asset.attach("Grip", on=body, at=(0, -.5, 0))
    asset.attach("clip", on=body, at=(.15, -.5, .1))
    return asset
"""


@pytest.fixture
def stub_pictures(workspace, monkeypatch):
    """Exercise bundle, camera and composition code with predictable viewport pixels and a recording painter."""
    from greenware.view import overlays, pictures, sheets

    info = {"name": "test", "backend": "test"}

    def draw(_, *, views, **options):
        drawn = []
        for view in views:
            width, height = view["size"]
            rgb = bytes([70, 80, 90]) * (width * height - 1) + bytes([1, 2, 3])
            drawn.append({"size": [width, height], "rgb": rgb, "device": info})
        return {"views": drawn}

    calls = []

    def paint(image, camera, stored, record, overlays, *, legacy_attachments=False):
        calls.append((camera.get("attachment_labels"), camera.get("attachment_facing"), list(overlays),
                      legacy_attachments))
        image.putpixel((2, 4), (255, 0, 0) if legacy_attachments else (0, 255, 0))

    monkeypatch.setattr(sheets, "draw", lambda _: (info, [], {}))
    monkeypatch.setattr(pictures, "draw_views", draw)
    monkeypatch.setattr(overlays, "paint", paint)
    bundle = greenware.build("programs/marker_box.gw.py", text=PROGRAM).bundle
    return bundle, calls


def cameras(result):
    return json.loads(Path(result.cameras).read_text(encoding="utf-8"))


def test_marker_choices_are_per_view_and_replay_without_global_overlays(stub_pictures):
    bundle, calls = stub_pictures
    closeup = {"at": "Grip", "distance": 1, "attachment_labels": ["Grip"]}
    first = greenware.picture(bundle, views=[CAMERA, closeup, {**CAMERA, "attachment_facing": "clip"}], size=96)
    assert calls == [(["Grip"], None, [], False), (None, "clip", [], False)]
    saved = cameras(first)
    assert saved["greenware"] == "cameras-3"
    assert "attachment_labels" not in saved["views"][0]
    assert saved["views"][1]["attachment_labels"] == saved["views"][1]["ask"]["attachment_labels"] == ["Grip"]
    assert saved["views"][2]["attachment_facing"] == saved["views"][2]["ask"]["attachment_facing"] == "clip"
    image = Path(first.pictures[0]).read_bytes()
    for follow in (True, False):
        calls.clear()
        first = greenware.picture(bundle, cameras=first.cameras, follow=follow)
        assert calls == [(["Grip"], None, [], False), (None, "clip", [], False)]
        assert Path(first.pictures[0]).read_bytes() == image


def test_marker_shapes_and_unknown_exact_names_are_refused_on_all_routes(stub_pictures):
    bundle, calls = stub_pictures
    for fields, name in [
        ({"attachment_labels": "Grip"}, "attachment_labels"),
        ({"attachment_labels": ["Grip", "Grip"]}, "attachment_labels"),
        ({"attachment_labels": ["grip"]}, "attachment_labels"),
        ({"attachment_facing": ["clip"]}, "attachment_facing"),
        ({"attachment_facing": "missing"}, "attachment_facing"),
    ]:
        reply = three_ways("picture", bundle=bundle, views=[{**CAMERA, **fields}])
        assert reply["error"]["code"] == "BAD_ARGUMENT"
        assert "views[0]." + name in reply["error"]["message"]
    assert calls == []


@pytest.mark.parametrize("slot,value", [(None, "Grip"), ("ask", "Grip"), ("ask", []), (None, "missing")])
def test_cameras_reject_corrupted_marker_selections(stub_pictures, slot, value):
    bundle, _ = stub_pictures
    first = greenware.picture(bundle, views=[{**CAMERA, "attachment_facing": "clip"}], size=96)
    saved = cameras(first)
    field = saved["views"][0]
    if slot:
        field = field[slot]
    field["attachment_facing"] = value
    Path(first.cameras).write_text(json.dumps(saved), encoding="utf-8")
    with pytest.raises(greenware.GreenwareError) as refused:
        greenware.picture(bundle, cameras=first.cameras)
    assert refused.value.code == "BAD_CAMERAS"
    assert "views[0]" in refused.value.message
    assert refused.value.next

def test_per_view_markers_cross_routes_and_replay(workspace):
    bundle = greenware.build("programs/marker_box.gw.py", text=PROGRAM).bundle
    reply = three_ways("picture", bundle=bundle, views=[{**CAMERA, "attachment_labels": ["Grip"],
                                                         "attachment_facing": "Grip"}, CAMERA],
                       size=96, device="cpu", name="route")
    assert "error" not in reply, reply
    assert reply["views"][0]["attachment_labels"] == ["Grip"]
    assert reply["views"][0]["attachment_facing"] == "Grip"
    assert "attachment_labels" not in reply["views"][1]
    before = Path(reply["pictures"][0]).read_bytes()
    repeat = three_ways("picture", bundle=bundle, cameras=reply["cameras"], follow=False,
                        device="cpu", name="route")
    assert repeat["views"] == reply["views"]
    assert Path(repeat["pictures"][0]).read_bytes() == before


def test_visible_label_without_room_names_its_view(stub_pictures, monkeypatch):
    from greenware.view import overlays

    bundle, _ = stub_pictures
    monkeypatch.setattr(overlays, "paint", lambda *args, **kwargs: ["Grip"])
    result = greenware.picture(bundle, views=[CAMERA, {**CAMERA, "attachment_labels": ["Grip"]}], size=64)
    assert "view 2: these requested attachment labels did not fit: 'Grip'" in result.notes
    assert not any(note.startswith("view 1:") and "attachment labels" in note for note in result.notes)


def test_replay_retains_missing_marker_requests_until_a_socket_returns(stub_pictures, workspace):
    bundle, _ = stub_pictures
    ask = {"at": "group:body", "distance": 2, "attachment_labels": ["Grip", "clip"], "attachment_facing": "Grip"}
    first = greenware.picture(bundle, views=[ask], size=96, name="before_edit")
    source = workspace / "programs" / "marker_box.gw.py"
    source.write_text(PROGRAM.replace('    asset.attach("Grip", on=body, at=(0, -.5, 0))\n', ""), encoding="utf-8")
    greenware.build("programs/marker_box.gw.py")
    for follow in (True, False):
        absent = greenware.picture(bundle, cameras=first.cameras, follow=follow, name="during_edit")
        saved_view = cameras(absent)["views"][0]
        assert saved_view["unavailable_attachments"] == ["Grip"]
        assert saved_view["attachment_labels"] == saved_view["ask"]["attachment_labels"] == ["Grip", "clip"]
        assert saved_view["attachment_facing"] == saved_view["ask"]["attachment_facing"] == "Grip"
        assert "view 1: these selected attachment points are absent from this bundle: 'Grip'" in absent.notes
        repeat = greenware.picture(bundle, cameras=absent.cameras, follow=follow, name="during_edit_saved")
        assert repeat.notes[0] == absent.notes[0]
        assert cameras(repeat)["views"][0] == saved_view
    source.write_text(PROGRAM, encoding="utf-8")
    greenware.build("programs/marker_box.gw.py")
    restored = greenware.picture(bundle, cameras=repeat.cameras, follow=False, name="after_edit")
    assert "unavailable_attachments" not in cameras(restored)["views"][0]
    assert restored.views[0]["attachment_facing"] == "Grip"
    assert not any("absent from this bundle" in note for note in restored.notes)
