"""Disposable Windows Studio places. These tests never open an existing game."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

from engines.common import keep
from engines.studio_place import place
from helpers.three_ways import cli, sdk
from greenware.bundle.read import read_bundle
from greenware.ops.roblox_asset import asset_plan, importer, verify
from greenware.ops.roblox_native import _execute

pytestmark = [pytest.mark.engine, pytest.mark.roblox,
              pytest.mark.skipif(sys.platform != "win32", reason="Studio runs locally on the Windows PC")]


def build(name, **params):
    built = sdk("build", program=f"programs/{name}.gw.py", params=params)
    assert "bundle" in built, built
    return built["bundle"]


def stdio(op, **args):
    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport

    async def ask():
        transport = StdioTransport(command=sys.executable, args=["-m", "greenware", "mcp", "--workspace", str(Path.cwd())],
                                   env={k: os.environ[k] for k in ("GREENWARE_BUILT_LIST", "GREENWARE_ROBLOX",
                                        "LOCALAPPDATA", "APPDATA", "TEMP", "TMP", "PROGRAMDATA") if k in os.environ})
        async with Client(transport) as client:
            assert op in [t.name for t in await client.list_tools()]
            answer = await client.call_tool(op, args, raise_on_error=False)
            return json.loads(answer.content[0].text)

    return asyncio.run(ask())


@pytest.mark.parametrize("via, name", [(sdk, "potted"), (cli, "crate"), (stdio, "character")])
def test_native_through_all_routes(workspace, via, name, monkeypatch):
    if via is stdio:
        root = workspace / "game"
        made = sdk("init", path=str(root), harness="claude-code", targets=["roblox"])
        assert "error" not in made, made
        shutil.copytree(workspace / "programs", root / "programs", dirs_exist_ok=True)
        monkeypatch.chdir(root)
    folder = build(name)
    result = via("roblox", bundle=folder, editable=True, run=True)
    assert result.get("model") and result["editable"] and result["studio_version"], result
    model = Path(result["model"])
    receipt = Path(result["native_receipt"])
    assert model.parent == receipt.parent
    report = json.loads(receipt.read_text(encoding="utf-8"))
    checks = verify(asset_plan(read_bundle(folder)), report)
    assert checks["position_worst_mm"] < .1
    if name == "potted":
        assert len(report["switches"]) == result["levels"] - 1 >= 2
    elif name == "crate":
        assert checks["collision"] == 3
    else:
        assert checks["bones"] >= 15 and checks["sockets"] == 2
    keep("M1-20/" + name, {"receipt.json": report, "asset.rbxm": model})


_SAVE = """
output("snapshot", game:GetService("SerializationService"):SerializeInstancesAsync({asset}))
output("id", buffer.fromstring(asset:GetAttribute("GreenwareId")))
output("generation", buffer.fromstring(asset:GetAttribute("GreenwareGeneration")))
"""

_OPEN = """
local original = workspace.box
local api = require(original.Greenware)
local mesh = original.GamePointer.Value
assert(mesh:GetAttribute("LocalPaint") and mesh.Parent == original)
local function check(width)
    local edited = CFrame.new(7,11,-2) * CFrame.Angles(.01,.67,-.2)
    assert(original:GetPivot():FuzzyEq(edited,.0001), "moved placement")
    assert(original.GamePointer.Value == mesh and mesh.Name=="localFinish" and original.Name == "box")
    assert(mesh.Color.R>.98 and mesh.Color.G<.1 and mesh.Material==Enum.Material.Wood)
    assert(math.abs(mesh.Transparency-.2)<.00001 and mesh.CanTouch)
    assert(math.abs(mesh.Size.X * .28 - width*1.5*1.1)<.0001, "wrong local scale " .. tostring(mesh.Size))
    assert(math.abs(mesh.MeshContent.Object:GetSize().X * .28 - width)<.0001, "wrong new mesh")
    assert(math.abs(original:GetPivot():PointToObjectSpace(mesh.Position).Z - .38)<.0001, "lost mesh offset")
end
api.restore(original)
"""


def test_reopen_after_failed_then_valid_edit(workspace):
    first = asset_plan(read_bundle(build("box")))
    revised = asset_plan(read_bundle(build("box", width=.7)))
    initial = _execute(importer(first) + """
asset:ScaleTo(1.5)
asset:PivotTo(CFrame.new(7,11,-2) * CFrame.Angles(.01,.67,-.2))
local mesh = asset:FindFirstChildWhichIsA("MeshPart",true)
mesh.Size *= Vector3.new(1.1,1,1)
mesh.CFrame += asset:GetPivot().ZVector * .38
mesh.Color = Color3.fromRGB(252,18,52)
mesh.Name = "localFinish"
mesh.Material = Enum.Material.Wood
mesh.Transparency = .2
mesh.CanTouch = true
mesh:SetAttribute("LocalPaint",true)
local ref = Instance.new("ObjectValue")
ref.Name="GamePointer"
ref.Value=mesh
ref.Parent=asset
""" + _SAVE)
    assert initial["generation"].decode() == first["generation"]
    broken = json.loads(json.dumps(revised))
    broken["levels"][0]["primitives"][0]["key"] += "/changed"
    refused = _execute(_OPEN + """
check(.4)
local before = mesh.MeshContent.Object
local ok, why = pcall(function()
""" + importer(broken) + """
end)
assert(not ok and tostring(why):find("generated item"), tostring(why))
assert(mesh.MeshContent.Object == before)
check(.4)
local asset = original
""" + _SAVE, test_place=place(initial["snapshot"]))
    assert refused["generation"] == initial["generation"]
    updated = _execute(_OPEN + "check(.4)\n" + importer(revised) + """
assert(original == asset and asset.GamePointer.Value == mesh)
check(.7)
""" + _SAVE, test_place=place(refused["snapshot"]))
    assert updated["generation"].decode() == revised["generation"] != first["generation"]
    restored = _execute(_OPEN + "check(.7)\nlocal asset = original\n" + _SAVE,
                        test_place=place(updated["snapshot"]))
    assert restored["generation"] == updated["generation"]
    assert initial["id"] == refused["id"] == updated["id"] == restored["id"]
    for name, row in zip(("placed", "refused", "updated", "reopened"), (initial, refused, updated, restored)):
        path = workspace / (name + ".rbxl")
        path.write_bytes(place(row["snapshot"]))
        keep("M1-20/revisions", {path.name: path, name + ".json": {
            "placement": row["id"].decode(), "generation": row["generation"].decode()}})


_TRUCK = """
local edit = CFrame.new(-4, 7, 11) * CFrame.Angles(.03, .35, -.07)
local function checkTruck(truck, fleet, length, cargoZ, gateZ)
    assert(truck.DriverNote.Value == "West entrance" and truck:GetPivot():FuzzyEq(edit,.0001))
    local api = require(truck.Greenware)
    local data = game:GetService("HttpService"):JSONDecode(api.gameplayJSON(truck))
    local mail = data.project.mail
    assert(data.surface.tray == "wood" and data.surface.gate == "metal" and data.surface.wheel_front_left == "rubber")
    assert(mail.fleet == fleet and math.abs(mail.load_area_m[2] - length) < .00001)
    local function position(name)
        return truck:GetPivot():PointToObjectSpace(api.socket(truck, name).Position) * .28
    end
    assert((position("socket_cargo") - Vector3.new(0, .768, cargoZ)).Magnitude < .0001, "Cargo point moved")
    assert((position("socket_gate_tip") - Vector3.new(0, .749, gateZ)).Magnitude < .0001, "Gate did not stay open")
end
"""
_REOPEN_TRUCK = _TRUCK + """
local original = workspace.pipit
local api = require(original.Greenware)
local prior = api.gameplayJSON(original)
local restored = api.restore(original)
assert(api.gameplayJSON(original) == prior)
output("restored", buffer.fromstring(restored.gameplay_sha256))
"""


def test_truck_retains_the_open_gate_and_game_data_across_a_rejected_then_valid_delivery(workspace):
    program = Path(__file__).resolve().parents[2] / "examples/pipit/pipit.gw.py"
    shutil.copyfile(program, workspace / "programs/pipit.gw.py")
    first = asset_plan(read_bundle(build("pipit")))
    revised = asset_plan(read_bundle(build("pipit", wheelbase=2.22, enamel="#18797A", fleet=49)))
    first_map, = first["base_maps"]
    revised_map, = revised["base_maps"]
    assert first_map != revised_map
    old = "checkTruck(original, 27, 1.616, -.775, -2.012)\n" + _check_lettering(first_map)
    new = "checkTruck(original, 49, 1.876, -.905, -2.272)\n" + _check_lettering(revised_map)
    initial = _execute(_TRUCK + importer(first) + """
asset:PivotTo(edit)
local note = Instance.new("StringValue")
note.Name, note.Value, note.Parent = "DriverNote", "West entrance", asset
assert(require(asset.Greenware).move(asset,"tailgate",-90) == -90)
local original = asset
""" + old + _SAVE)
    broken = json.loads(json.dumps(revised))
    broken["levels"][0]["primitives"][0]["key"] += "/changed"
    rejected = _execute(_REOPEN_TRUCK + old + """
local note = original.DriverNote
local ok, why = pcall(function()
""" + importer(broken) + """
end)
assert(not ok and tostring(why):find("generated item"), tostring(why))
assert(original.DriverNote == note and api.gameplayJSON(original) == prior)
local asset = original
""" + old + _SAVE, test_place=place(initial["snapshot"]))
    updated = _execute(_REOPEN_TRUCK + old + "local note = original.DriverNote\n" + importer(revised) + """
assert(asset == original and asset.DriverNote == note and api.gameplayJSON(original) ~= prior)
output("revised", buffer.fromstring(receipt.gameplay_sha256))
""" + new + _SAVE, test_place=place(rejected["snapshot"]))
    reopened = _execute(_REOPEN_TRUCK + new + "local asset = original\n" + _SAVE,
                        test_place=place(updated["snapshot"]))
    assert initial["id"] == rejected["id"] == updated["id"] == reopened["id"]
    assert initial["generation"] == rejected["generation"] == first["generation"].encode()
    assert updated["generation"] == reopened["generation"] == revised["generation"].encode()
    assert rejected["restored"] == updated["restored"] == hashlib.sha256(first["gameplay_json"].encode()).hexdigest().encode()
    assert updated["revised"] == reopened["restored"] == hashlib.sha256(revised["gameplay_json"].encode()).hexdigest().encode()
    for name, row in zip(("placed", "rejected", "updated", "reopened"), (initial, rejected, updated, reopened)):
        path = workspace / (name + ".rbxl")
        path.write_bytes(place(row["snapshot"]))
        keep("M1-20/pipit", {path.name: path, name + ".json": {
            key: value.decode() for key, value in row.items() if key != "snapshot"}})


def test_many_joint_cycles_survive_save_and_revision_without_inventing_an_offset(workspace):
    program = Path(__file__).resolve().parents[2] / "examples/pipit/pipit.gw.py"
    shutil.copyfile(program, workspace / "programs/pipit.gw.py")
    plan = asset_plan(read_bundle(build("pipit")))
    revised = asset_plan(read_bundle(build("pipit", fleet=49)))
    placed = _execute(importer(plan) + """
local api = require(asset.Greenware)
local gate = asset.tailgate:FindFirstChildWhichIsA("MeshPart")
local wheel = asset.steer_left.roll_front_left:FindFirstChildWhichIsA("MeshPart")
asset:ScaleTo(1.25)
asset:PivotTo(CFrame.new(4,2,-3)*CFrame.Angles(.03,.35,-.07))
wheel.CFrame *= CFrame.new(.15,.02,-.11)*CFrame.Angles(.13,.15,0)
for _,p in ipairs({gate,wheel}) do
    p:SetAttribute("GameEdit",p.CFrame)
end
for i=1,64 do
    api.move(asset,"tailgate",-90)
    api.move(asset,"steer_left",21)
    api.move(asset,"roll_front_left",-126)
    api.move(asset,"tailgate",0)
    api.move(asset,"steer_left",0)
    api.move(asset,"roll_front_left",0)
    for _,p in ipairs({gate,wheel}) do
        local rest = p:GetAttribute("GWRest")
        local ref = p:GetAttribute("GWPlacement") or rest
        assert(rest:FuzzyEq(ref,.00001),"Reference pose drifted at cycle "..i)
        assert(p.CFrame:FuzzyEq(p:GetAttribute("GameEdit"),.0001),"Game edit moved at cycle "..i)
    end
end
api.move(asset,"steer_left",-18)
api.move(asset,"roll_front_left",87)
api.move(asset,"tailgate",-57)
for _,p in ipairs({gate,wheel}) do p:SetAttribute("GamePose",p.CFrame) end
""" + _SAVE)
    after = _execute("""
local original = workspace.pipit
local gate = original.tailgate:FindFirstChildWhichIsA("MeshPart")
local wheel = original.steer_left.roll_front_left:FindFirstChildWhichIsA("MeshPart")
require(original.Greenware).restore(original)
""" + importer(revised) + """
assert(asset == original)
for _,p in ipairs({gate,wheel}) do
    assert(p:IsDescendantOf(asset) and p.CFrame:FuzzyEq(p:GetAttribute("GamePose"),.0001),"Lost edit after revision")
end
GW.move(asset,"roll_front_left",0)
GW.move(asset,"tailgate",0)
GW.move(asset,"steer_left",0)
for _,p in ipairs({gate,wheel}) do
    assert(p.CFrame:FuzzyEq(p:GetAttribute("GameEdit"),.0001),"Lost edit after reset")
end
local hinge = asset.tailgate.PrimaryPart:FindFirstChildWhichIsA("HingeConstraint")
local origin, mesh = gate.CFrame, gate.MeshContent.Object
hinge.Attachment1.Axis = Vector3.yAxis
for _,try in ipairs({function() GW.move(asset,"tailgate",-70) end,
                     function() GW.import(payload,source,asset) end}) do
    local ok, why = pcall(try)
    assert(not ok and tostring(why):find("Changed joint axis"),tostring(why))
    assert(gate.CFrame == origin and gate.MeshContent.Object == mesh and asset.tailgate:GetAttribute("GWTravel")==0)
    assert(hinge.Attachment1.Axis:FuzzyEq(Vector3.yAxis,.00001))
end
""" + _SAVE, test_place=place(placed["snapshot"]))
    assert placed["id"] == after["id"] and after["generation"].decode() == revised["generation"]


def _check_lettering(tag):
    return """
do
    local encoding = game:GetService("EncodingService")
    local shared, count = nil, 0
    for _, part in ipairs(original:GetDescendants()) do
        if part:GetAttribute("GreenwareMaterial") == "lettering" then
            local image = assert(part.TextureContent.Object)
            assert(shared == nil or shared == image)
            shared, count = image, count + 1
        end
    end
    assert(count >= 3 and shared.Size == Vector2.new(512,256))
    local bytes = buffer.tostring(shared:ReadPixelsBuffer(Vector2.zero, shared.Size))
    local sum = encoding:ComputeStringHash(bytes,Enum.HashAlgorithm.Sha256):gsub(".",function(c)
        return string.format("%02x",c:byte())
    end)
    assert("512x256/" .. sum == "%s", "Wrong fleet number on the linked texture")
end
""".replace("%s", tag)


def test_truck_atlas_reaches_the_live_studio_picture_and_receipt(workspace):
    program = Path(__file__).resolve().parents[2] / "examples/pipit/pipit.gw.py"
    shutil.copyfile(program, workspace / "programs/pipit.gw.py")
    folder = build("pipit", fleet=7, enamel="#E8A52B", wheelbase=1.72)
    plan = asset_plan(read_bundle(folder))
    result = sdk("matrix", bundle=folder, engines=["roblox"])
    assert result.get("ok"), result
    engine, = result["engines"]
    report = json.loads(Path(engine["receipt"]).read_text(encoding="utf8"))
    tag, = plan["base_maps"]
    assert verify(plan, report)["base_maps"] == 1
    for level in report["levels"]:
        lettering = [row for row in level["parts"] if row["material"] == "lettering"]
        assert lettering and all(row["base_map"] == tag for row in lettering)
    from greenware import GreenwareError
    lettering[0]["base_map_source"] = "cleared"
    with pytest.raises(GreenwareError, match="base colour"):
        verify(plan, report)
    lettering[0]["base_map_source"] = "generated"
    lettering[0]["base_map"] = "wrong"
    with pytest.raises(GreenwareError, match="base colour"):
        verify(plan, report)
    directory = Path(folder) / "matrix" / "roblox"
    keep("M1-20/lettering", {p.name: p for p in [*directory.glob("*.png"), directory / "receipt.json"]})


def test_game_owns_its_texture_overrides_and_failed_writes_leave_the_link_intact(workspace):
    program = Path(__file__).resolve().parents[2] / "examples/pipit/pipit.gw.py"
    shutil.copyfile(program, workspace / "programs/pipit.gw.py")
    before = asset_plan(read_bundle(build("pipit")))
    after = asset_plan(read_bundle(build("pipit", fleet=49)))
    site = 'attribute(item,"GWContent",nextItem:GetAttribute("GWContent"))'
    revision = importer(after)
    assert site in revision
    fault = revision.replace(site, site + '\n if item == link then touched=true error("after texture") end', 1)
    report_check = """
local function checkImages(observed, key)
    local seen = 0
    for _, level in ipairs(observed.levels) do
        for _, row in ipairs(level.parts) do
            if row.key == "1///lettering" then
                assert(not row.base_map and row.base_map_source == "project")
            elseif row.key == "2///lettering" then
                assert(not row.base_map and row.base_map_source == "cleared")
            elseif row.material == "lettering" then
                assert(row.base_map == key and row.base_map_source == "generated")
            else
                continue
            end
            seen += 1
        end
    end
    assert(seen == 6)
end
"""
    code = report_check + importer(before) + """
local original = asset
local link = assert(original:FindFirstChild("lettering_0"))
local custom = assert(original:FindFirstChild("lettering_1"))
local clear = assert(original:FindFirstChild("lettering_2"))
local image, tag = link.TextureContent.Object, link:GetAttribute("GWImage")
local holder = link.MeshContent.Object
local stored = original.GreenwareData
local localTexture = Content.fromUri("rbxasset://textures/whiteCircle.png")
custom.TextureContent = localTexture
clear.TextureContent = Content.none
checkImages(require(original.Greenware).restore(original), tag)
assert(clear:GetAttribute("GWImageOff") and not clear:GetAttribute("GWImage"))
local touched = false
local ok, why = pcall(function()
""" + fault + """
end)
assert(touched and not ok and tostring(why):find("after texture"), tostring(why))
assert(original.GreenwareData == stored and link:GetAttribute("GWImage") == tag)
assert(link.MeshContent.Object == holder and link.TextureContent.Object == image)
assert(custom.TextureContent == localTexture and clear.TextureContent == Content.none)
local originalPixel = image:ReadPixelsBuffer(Vector2.zero,Vector2.one)
image:WritePixelsBuffer(Vector2.zero,Vector2.one,buffer.create(4))
local edited, issue = pcall(function()
""" + revision + """
end)
assert(not edited and tostring(issue):find("Local texture edits"), tostring(issue))
assert(original.GreenwareData == stored and link.TextureContent.Object == image)
assert(buffer.readu32(image:ReadPixelsBuffer(Vector2.zero,Vector2.one),0)==0)
image:WritePixelsBuffer(Vector2.zero,Vector2.one,originalPixel)
""" + revision + """
assert(asset == original and link.TextureContent.Object ~= image)
assert(link:GetAttribute("GWImage") and link:GetAttribute("GWImage") ~= tag)
assert(custom.TextureContent == localTexture and clear.TextureContent == Content.none)
checkImages(receipt, link:GetAttribute("GWImage"))
""" + _SAVE
    installed = _execute(code)
    reopened = _execute(report_check + """
local asset = workspace.pipit
local observed = require(asset.Greenware).restore(asset)
local link = asset:FindFirstChild("lettering_0")
checkImages(observed, link:GetAttribute("GWImage"))
assert(link.TextureContent.Object)
assert(asset:FindFirstChild("lettering_1").TextureContent == Content.fromUri("rbxasset://textures/whiteCircle.png"))
assert(asset:FindFirstChild("lettering_2").TextureContent == Content.none)
output("status",buffer.fromstring("restored"))
""", test_place=place(installed["snapshot"]))
    assert reopened["status"] == b"restored"


def test_typed_materials_rig_pose_and_both_kinds_of_travel(workspace):
    plans = {name: asset_plan(read_bundle(build(name))) for name in ("character", "bracket", "cabinet", "frame")}
    samples = """
local roles=Instance.new("Folder")
roles.Name="GreenwareRoles"
roles.Parent=game:GetService("ReplicatedStorage")
local roof=Instance.new("Part")
roof.Name="roof"
roof.Material=Enum.Material.Slate
roof.Parent=roles
"""
    code = samples + "\n".join(
        "do\n" + importer(plan) + """
output(asset.Name,buffer.fromstring(game:GetService("HttpService"):JSONEncode(receipt)))
end
""" for plan in plans.values())
    rows = _execute(code + """
local a = workspace.character
local api = require(a.Greenware)
local copy = a:Clone()
copy:PivotTo(CFrame.new(12,-2,10))
copy.Parent = workspace
local left, right, separate = api.socket(a,"socket_grip_l"),api.socket(a,"socket_grip_r"),api.socket(copy,"socket_grip_l")
local cuff = a:FindFirstChild("cuff_l",true)
local original = cuff.CFrame
api.pose(a,"arm_l",CFrame.Angles(.58,0,.2))
api.pose(a,"forearm_l",CFrame.Angles(-.32,.1,0))
assert((cuff.Position-original.Position).Magnitude > .05, "collision did not follow the skeleton")
local moved = api.socket(a,"socket_grip_l")
assert((left.Position-moved.Position).Magnitude > .05, "hand did not follow two bones")
assert(api.socket(a,"socket_grip_r"):FuzzyEq(right,.00001), "other arm moved")
assert(api.socket(copy,"socket_grip_l"):FuzzyEq(separate,.00001), "another figure moved")
api.pose(a,"arm_l",CFrame.identity)
api.pose(a,"forearm_l",CFrame.identity)
assert(cuff.CFrame:FuzzyEq(original,.0001), "collision did not return to the rest pose")
local b=workspace.bracket
local part=b:FindFirstChildWhichIsA("MeshPart",true)
assert(#api.values(b,part).part==#part.MeshContent.Object:GetVertices())
local lamp = api.socket(b,"socket_lamp")
assert(api.move(b,"arm",1000)==80)
assert((lamp.Position-api.socket(b,"socket_lamp").Position).Magnitude>.1)
assert(api.move(b,"arm",-1000)==-80)
local drawer=workspace.cabinet:FindFirstChild("drawer",true)
local rest=drawer:GetPivot()
local metres=api.move(workspace.cabinet,"drawer",1000)
assert(math.abs((drawer:GetPivot().Position-rest.Position).Magnitude*.28-math.abs(metres))<.0001)
local positions={left=left.Position.Magnitude,offset=(left.Position-moved.Position).Magnitude,slide=metres}
output("motion",buffer.fromstring(game:GetService("HttpService"):JSONEncode(positions)))
""")
    for name, plan in plans.items():
        report = json.loads(rows[name])
        checks = verify(plan, report, {"roof": "Slate"})
        assert checks["position_worst_mm"] < .1
        keep("M1-20/motion", {name + ".json": report})
    keep("M1-20/motion", {"motion.json": json.loads(rows["motion"])})


def test_studio_neon_follows_lamp_revisions_and_keeps_project_finishes(workspace):
    from greenware.ops.roblox_asset import _literal

    src = Path(__file__).parents[1] / "fixtures" / "lantern.gw.py"
    shutil.copyfile(src, workspace / "programs/lantern.gw.py")
    on = build("lantern")
    lit = asset_plan(read_bundle(on))
    result = sdk("matrix", bundle=on, engines=["roblox"])
    report, = result["engines"]
    assert result["ok"] and report["ok"], (report["error"], report["mismatches"])
    dark = asset_plan(read_bundle(build("lantern", brightness=0)))
    off = json.dumps(dark, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    code = importer(lit) + "\nlocal off = " + _literal(off) + """
local bulb = asset:FindFirstChild("amber_0",true)
local far = asset:FindFirstChild("amber_1",true)
local pilot = asset:FindFirstChild("pilot_0",true)
local custom = asset:FindFirstChild("pilot_1",true)
assert(bulb.Material == Enum.Material.Neon and far.Material == Enum.Material.Neon)
assert(bulb.Color.R > .9 and bulb.Color.R > bulb.Color.G and bulb.Color.G > bulb.Color.B)
assert(bulb.Color == far.Color and pilot.Material == Enum.Material.Neon)
local original = bulb.Color
pilot.Material = Enum.Material.Wood
pilot.Color = Color3.fromRGB(2,7,91)
local override = pilot.Color
-- A local edit can coincide exactly with the next authored revision.
local dark = game:GetService("HttpService"):JSONDecode(off)
for _, p in ipairs(dark.levels[2].primitives) do
    if p.material == "pilot" then custom.Color = Color3.new(table.unpack(p.color)) end
end
custom.Material = Enum.Material.SmoothPlastic
local chosen = custom.Color
assert(chosen.B < .2)
assert(GW.import(off,source,asset) == asset)
assert(bulb.Material == Enum.Material.SmoothPlastic and bulb.Color.R < .2)
assert(far.Material == Enum.Material.SmoothPlastic)
assert(pilot.Material == Enum.Material.Wood and pilot.Color == override)
assert(custom.Material == Enum.Material.SmoothPlastic and custom.Color == chosen)
""" + _SAVE + """
assert(GW.import(payload,source,asset) == asset)
assert(bulb.Material == Enum.Material.Neon and bulb.Color == original)
assert(pilot.Material == Enum.Material.Wood and pilot.Color == override)
assert(custom.Material == Enum.Material.SmoothPlastic and custom.Color == chosen)
output("status",buffer.fromstring("relit"))
"""
    saved = _execute(code)
    assert saved["status"] == b"relit"
    reopened = _execute("""
local prior = workspace.lantern
require(prior.Greenware).restore(prior)
local custom = prior:FindFirstChild("pilot_1",true)
local chosen = custom.Color
assert(chosen.B < .2)
""" + importer(lit) + """
assert(asset == prior and asset:FindFirstChild("amber_0",true).Material == Enum.Material.Neon)
assert(custom.Material == Enum.Material.SmoothPlastic and custom.Color == chosen)
output("status",buffer.fromstring("reopened"))
""", test_place=place(saved["snapshot"]))
    assert reopened["status"] == b"reopened"


def test_studio_counts_partial_coverage_and_reflects_the_sun_on_a_live_black_part(workspace):
    from greenware.ops.roblox_asset import source

    plan = asset_plan(read_bundle(build("box")))
    # One stud per pixel. Each bar starts exactly at a pixel boundary.
    # A single centre ray would lose the first bar and overfill the third.
    code = importer(plan) + source("roblox_rays.luau") + """
local p=asset:FindFirstChildWhichIsA("MeshPart",true)
for i=1,4 do
    local bar=if i==1 then p else p:Clone()
    bar:SetAttribute("GWKey","mesh/bar"..i)
    bar.Color=Color3.new(0,0,0)
    bar.Size=Vector3.new(i/4,6,1)
    bar.CFrame=CFrame.new(2*i-5+i/8,0,0)
    bar.Parent=asset
end
local dark={0,0,0}
drawStudio(asset,{size=16,sky_diffuse=1,
    light={sun={0,0,1},sun_colour={1,1,1},sun_lambert=2.8/math.pi,sky={up=dark,down=dark,horizon=dark}},
    views={{name="front",eye={0,0,40},target=dark,up={0,1,0},radius=10,height=16}}})
"""
    row = _execute(code)["front"][8*16*4:9*16*4]
    assert list(row[3::4]) == [0]*5 + [64, 0, 127, 0, 191, 0, 255, 0, 0, 0, 0]
    assert 0 < row[5*4] < row[7*4] < row[9*4] < row[11*4]
    assert row[11*4] > 50  # a direct highlight even with no ambient light


@pytest.mark.parametrize("name", ["frame", "potted", "character", "cabinet", "crate", "building"])
def test_same_generation_and_same_three_views(workspace, name):
    engines = ["roblox", "three", "godot", "blender", "unity", "unreal"]
    folder = build(name)
    result = sdk("matrix", bundle=folder, engines=engines)
    assert "engines" in result, result
    files = {"summary.json": result}
    if result["sheet"]:
        files["all.png"] = result["sheet"]
    for entry in result["engines"]:
        path = Path(folder) / "matrix" / entry["engine"]
        for f in [*path.glob("*.png"), path / "receipt.json"]:
            if f.is_file():
                files[entry["engine"]+"-"+f.name] = f
    keep("M1-20/six/"+name, files)
    assert result["ok"], [(e["engine"], e["mismatches"], e.get("error")) for e in result["engines"] if not e["ok"]]
    assert [e["engine"] for e in result["engines"]] == engines
    for e in result["engines"]:
        assert set(e["checks"]["pictures"]["views"]) == {"front", "right", "top"}
        got = json.loads(Path(e["receipt"]).read_text(encoding="utf-8"))
        assert got["bundle_generation"] == result["bundle_generation"]
        if e["engine"] == "roblox":
            assert e["renderer"].startswith("Studio EditableMesh raycasts")
            assert e["checks"]["loaded_plan_sha256"] == got["plan_sha256"] and e["loaded"] == []
            assert len(e["checks"].get("far", [])) == len(got["levels"])-1
            assert got["rays"] and all(row["hits"] for row in got["rays"])
            for row in got["rays"]:
                assert row["triangles"] and len(row["triangles"]) == row["parts"]
            if name == "building":
                front, far = got["rays"][1], got["rays"][-1]
                assert sum(front["triangles"].values()) > sum(far["triangles"].values())
                assert e["checks"]["far"][0]["passed"]
        else:
            assert e["loaded"] and all(row["same_as_bundle"] for row in e["loaded"])


def test_preserve_a_scaled_moving_child_and_refuse_changed_mesh_or_joint(workspace):
    plan = asset_plan(read_bundle(build("bracket")))
    code = importer(plan) + """
local arm=asset:FindFirstChild("arm",true)
local child=arm:FindFirstChildWhichIsA("MeshPart",true)
asset:ScaleTo(1.5)
asset:PivotTo(CFrame.new(-3,5,7)*CFrame.Angles(.3,-.8,.12))
child.CFrame*=CFrame.new(.38,-.06,.102)*CFrame.Angles(.06,.2,-.1)
GW.move(asset,"arm",37)
local start=child.CFrame
for k=1,2 do
    local changed=GW.import(payload,source,asset)
    assert(asset==changed and child:IsDescendantOf(asset))
    assert(child.CFrame:FuzzyEq(start,.0001),"lost user's local edit while moving")
end
local link=arm:FindFirstChildWhichIsA("HingeConstraint",true)
link.LowerAngle=-31
local ok,why=pcall(GW.import,payload,source,asset)
assert(not ok and tostring(why):find("Changed constraint"),tostring(why))
assert(link.LowerAngle==-31)
link.LowerAngle=-80
local mesh=child.MeshContent.Object
local id=mesh:GetVertices()[1]
local before=mesh:GetPosition(id)
local edited=before+Vector3.new(.001,-.005,0)
mesh:SetPosition(id,edited)
for _,try in ipairs({function() GW.restore(asset) end, function() GW.import(payload,source,asset) end}) do
    local good,issue=pcall(try)
    assert(not good and tostring(issue):find("Local mesh edits"), tostring(issue))
    assert(child.MeshContent.Object==mesh and mesh:GetPosition(id)==edited)
end
mesh:SetPosition(id,before)
local uv=mesh:GetUVs()[1]
mesh:SetUV(uv,mesh:GetUV(uv)+Vector2.new(.1,0))
assert(not pcall(GW.import,payload,source,asset))
assert(child.CFrame:FuzzyEq(start,.0001))
output("status",buffer.fromstring("protected"))
"""
    assert _execute(code)["status"] == b"protected"


def test_saved_json_is_lossless_and_ambiguous_or_damaged_data_never_replaces_the_placement(workspace):
    metadata = {"surface": {"body": "wood"}, "mass_kg": 27.5,
                "project": {"mail": {"label": "Pêche ]=] 🥝", "missing": None,
                                     "manifest": [{}, [], 9007199254740993]}}}
    (workspace / "programs/parcel.gw.py").write_text(f"""
from greenware import Asset, box
PARAMS = {{"width": 0.4}}
def build(p):
    a = Asset("parcel")
    a.part(box(p.width, 1, 1), group="body", material="wood", at=(0, 0, .5))
    a.gameplay(**{metadata!r})
    return a
""", encoding="utf-8")
    before = asset_plan(read_bundle(build("parcel")))
    after = asset_plan(read_bundle(build("parcel", width=.65)))
    code = importer(before) + """
local original, api = asset, require(asset.Greenware)
local mesh = asset:FindFirstChildWhichIsA("MeshPart",true)
local initial, data = mesh.MeshContent.Object, asset.GreenwareData
local generation, id = asset:GetAttribute("GreenwareGeneration"), asset:GetAttribute("GreenwareId")
local raw = api.gameplayJSON(asset)
output("json", buffer.fromstring(raw))
local function unchanged()
    assert(original.GreenwareData == data and original:GetAttribute("GreenwareGeneration") == generation)
    assert(original:GetAttribute("GreenwareId") == id and api.gameplayJSON(original) == raw)
    assert(mesh.MeshContent.Object == initial and math.abs(mesh.Size.X*.28-.4)<.0001)
end
for _, child in ipairs({data, original.Greenware}) do
    local duplicate = child:Clone()
    duplicate.Parent = original
    assert(not pcall(api.gameplayJSON,original))
    local ok, why = pcall(function()
""" + importer(after) + """
    end)
    assert(not ok and tostring(why):find("Ambiguous"), tostring(why))
    assert(duplicate.Parent == original and child.Parent == original)
    duplicate:Destroy()
    unchanged()
end
local reached = false
local ok, why = pcall(function()
"""
    # Corrupt only the incoming folder, once it is already parented to the live placement.
    site = 'assign(fresh,"Parent",old)'
    assert site in importer(after)
    code += importer(after).replace(site, site + '\n reached=true fresh:SetAttribute("SHA256", "damaged")', 1)
    code += """
end)
assert(reached and not ok and tostring(why):find("Damaged saved data"), tostring(why))
unchanged()
output("status",buffer.fromstring("recovered"))
"""
    result = _execute(code)
    assert result["status"] == b"recovered"
    assert result["json"] == before["gameplay_json"].encode() and json.loads(result["json"]) == metadata


def test_recover_when_a_write_fails_after_apply_mesh(workspace):
    before = asset_plan(read_bundle(build("box")))
    after = asset_plan(read_bundle(build("box", width=.65)))
    code = importer(before) + """
local original=asset
local mesh=asset:FindFirstChildWhichIsA("MeshPart",true)
local initial=mesh.MeshContent.Object
local data=asset.GreenwareData
asset:PivotTo(CFrame.new(3,6,1)*CFrame.Angles(.1,0,-.9))
local start=mesh.CFrame
local generation=asset:GetAttribute("GreenwareGeneration")
local touched=false
local ok, issue=pcall(function()
"""
    # Put a fault in this copy's apply path, leaving the embedded helper's source identical.
    site = 'attribute(item,"GWContent",nextItem:GetAttribute("GWContent"))'
    assert site in importer(after)
    code += importer(after).replace(site, site + '\n touched=true error("planted write failure")', 1)
    code += """
end)
assert(touched and not ok and tostring(issue):find("planted write failure"),tostring(issue))
assert(original.GreenwareData==data and original:GetAttribute("GreenwareGeneration")==generation)
assert(mesh.MeshContent.Object==initial and mesh.CFrame:FuzzyEq(start,.0001))
assert(math.abs(mesh.MeshContent.Object:GetSize().X*.28-.4)<.0001)
output("status",buffer.fromstring("recovered"))
"""
    assert _execute(code)["status"] == b"recovered"
