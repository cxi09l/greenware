-- Append this challenge to src/greenware/ops/roblox_import.luau and run it in a new, empty local place.
local label = "GreenwareStorageProbe"
local plan = {
    schema = "greenware-roblox-1", asset = label, bundle_generation = "disposable", level = 0,
    glb_sha256 = "runtime fixture", metres_per_stud = 0.28, mesh_parts = 1,
    skipped = {}, size_studs = {2, 2, 0},
    primitives = {{
        material = "paper",
        positions_m = {{-0.14, 0, 0.28}, {0.14, 0, 0.28}, {-0.14, 0.56, 0.28}},
        normals = {{0, 0, 1}, {0, 0, 1}, {0, 0, 1}},
        uv0 = {{0.1, 0.2}, {0.9, 0.2}, {0.1, 0.7}}, indices = {0, 1, 2},
        color = {0.5, 0.3, 0.9}, opacity = 0.5, two_sided = true,
    }},
}
assert(not workspace:FindFirstChild(label))
local ok, message = pcall(importGreenware, plan)
assert(not ok and string.find(tostring(message), "Native bounds differ", 1, true), tostring(message))
assert(not workspace:FindFirstChild(label), "failed import partially entered workspace")
plan.size_studs = {1, 2, 0}
local original, report = importGreenware(plan)
assert(original.Parent == workspace and #original:GetChildren() == 1)
assert(#report.parts == 1 and report.parts[1].triangles == 1 and report.parts[1].two_sided)
assert(math.abs(report.min_studs[1] + 0.5) < 1e-5 and math.abs(report.max_studs[3] - 1) < 1e-5)
local duplicateOK, duplicateMessage = pcall(importGreenware, plan)
assert(not duplicateOK and string.find(tostring(duplicateMessage), "Workspace already contains", 1, true))
assert(workspace:FindFirstChild(label) == original)
print("GREENWARE_PROBE " .. game:GetService("HttpService"):JSONEncode(report))
