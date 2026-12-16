-- Version 1, server only. No persistent asset IDs or live editor data in clones.
local prototype, busy = nil, false
local function bake(model)
	for _, part in model:GetDescendants() do
		if not part:IsA("MeshPart") then continue end
		local editable = assert(part.MeshContent.Object, "Expected a temporary mesh")
		local status, content = AssetService:CreateDataModelContentAsync(Content.fromObject(editable))
		assert(status == Enum.CreateContentResult.Success and typeof(content) == "Content", "Session mesh creation failed: "..tostring(status))
		local saved = AssetService:CreateMeshPartAsync(content, {
			CollisionFidelity=part.CollisionFidelity, RenderFidelity=part.RenderFidelity})
		local size, two = part.Size, part.DoubleSided
		part:ApplyMesh(saved)
		part.Size, part.DoubleSided = size, two
		saved:Destroy()
		editable:Destroy()
		assert(part.MeshContent == content, "Studio did not bind the session mesh")
	end
end

local function buildPrototype()
	assert(digest(payload) == expected, "Greenware prop data changed. Regenerate the Rojo module.")
	local model = prepare(payload, game:GetService("ReplicatedStorage"):FindFirstChild("GreenwareRoles"))
	local ok, why = pcall(bake,model)
	if not ok then
		for _, part in model:GetDescendants() do
			if part:IsA("MeshPart") and part.MeshContent.Object then part.MeshContent.Object:Destroy() end
		end
		model:Destroy()
		error(why,0)
	end
	model:SetAttribute("GreenwarePlanHash",expected)
	return model
end

local function clone()
	localPlace()
	local run = game:GetService("RunService")
	assert(run:IsServer() and run:IsRunning(), "Require this prop from the local Play server")
	while busy do task.wait() end
	if not prototype then
		busy = true
		local ok, result = pcall(buildPrototype)
		busy = false
		if not ok then error(result,0) end
		prototype = result
	end
	return prototype:Clone()
end
return table.freeze({version=1, sha256=expected, clone=clone, move=GW.move, level=GW.level})
