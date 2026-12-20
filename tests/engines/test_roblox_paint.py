"""A Studio readback must cover all three painted corners before hue can be qualified."""
import sys

import pytest

from greenware.ops.roblox_asset import core
from greenware.ops.roblox_native import _execute

pytestmark = [pytest.mark.engine, pytest.mark.roblox,
              pytest.mark.skipif(sys.platform != "win32", reason="Studio runs locally on Windows")]


def test_missing_face_colour_cannot_verify_white_paint():
    # Exercise the shipped Luau paint routine with an instrumented readback.
    source, end, _ = core().rpartition("return GW")
    assert end
    result = _execute(source + """
local p = {colors = {{1,1,1,1}}, indices = {0,0,0}}
local mesh = {}
function mesh:AddColor() return 7 end
function mesh:SetFaceColors(face, ids) self.ids = ids end
function mesh:GetFaceColors() return self.observed or self.ids end
function mesh:GetColor() return Color3.new(1,1,1) end
function mesh:GetColorAlpha() return 1 end
local count, neutral = paint(mesh, p, {1})
assert(count == 1 and neutral)
for _, ids in ipairs({{}, {7,7}, {7,8,7}, {7,7,7,7}}) do
    mesh.observed = ids
    local ok, reason = pcall(paint, mesh, p, {1})
    assert(not ok and string.find(tostring(reason), "Studio changed vertex paint", 1, true))
end
output("proof", buffer.fromstring("checked"))
""")
    assert result["proof"] == b"checked"
