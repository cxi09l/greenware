-- Greenware's generated Studio script appends a validated, single-level plan and a call below.
-- Coordinates in that plan use glTF's X/Y/Z axes, in metres. Studio uses studs.
local function asVector3(values)
	return Vector3.new(values[1], values[2], values[3])
end

local function components(vector)
	return {vector.X, vector.Y, vector.Z}
end

local function fillMesh(mesh, primitive, metresPerStud)
	local low = asVector3(primitive.positions_m[1])
	local high = low
	for _, values in ipairs(primitive.positions_m) do
		local position = asVector3(values)
		low = low:Min(position)
		high = high:Max(position)
	end
	local center = (low + high) / 2
	local vertices, normals, uvs = {}, {}, {}
	for index, values in ipairs(primitive.positions_m) do
		vertices[index] = mesh:AddVertex((asVector3(values) - center) / metresPerStud)
		normals[index] = mesh:AddNormal(asVector3(primitive.normals[index]))
		local uv = primitive.uv0[index]
		uvs[index] = mesh:AddUV(Vector2.new(uv[1], uv[2]))
	end
	local faces = {}
	for i = 1, #primitive.indices, 3 do
		local a, b, c = primitive.indices[i] + 1, primitive.indices[i + 1] + 1, primitive.indices[i + 2] + 1
		local face = mesh:AddTriangle(vertices[a], vertices[b], vertices[c])
		mesh:SetFaceNormals(face, {normals[a], normals[b], normals[c]})
		mesh:SetFaceUVs(face, {uvs[a], uvs[b], uvs[c]})
		table.insert(faces, face)
	end
	return center / metresPerStud, vertices, faces
end

-- Read through the mesh linked to the native part. The render-space scale is Size / MeshSize.
local function readPart(part, primitive, vertices, faces, metresPerStud)
	local mesh = part.MeshContent.Object
	assert(mesh and mesh:IsA("EditableMesh"), "MeshPart lost its local mesh content")
	local size, original = part.Size, part.MeshSize
	local scale = Vector3.new(
		if original.X == 0 then 1 else size.X / original.X,
		if original.Y == 0 then 1 else size.Y / original.Y,
		if original.Z == 0 then 1 else size.Z / original.Z
	)
	local vertexCount, faceCount = #mesh:GetVertices(), #mesh:GetFaces()
	assert(vertexCount == #vertices and faceCount == #faces, "Native mesh topology changed")
	local low, high
	local worstPosition, worstNormal, worstUV = 0, 0, 0
	for i, vertex in ipairs(vertices) do
		local world = part.CFrame:PointToWorldSpace(mesh:GetPosition(vertex) * scale)
		low = if low then low:Min(world) else world
		high = if high then high:Max(world) else world
		local errorM = (world * metresPerStud - asVector3(primitive.positions_m[i])).Magnitude
		worstPosition = math.max(worstPosition, errorM)
	end
	for faceIndex, face in ipairs(faces) do
		local vertexIds = mesh:GetFaceVertices(face)
		local normalIds = mesh:GetFaceNormals(face)
		local uvIds = mesh:GetFaceUVs(face)
		for corner = 1, 3 do
			local i = 1 + primitive.indices[(faceIndex - 1) * 3 + corner]
			assert(vertexIds[corner] == vertices[i], "Native face order changed")
			local normal = mesh:GetNormal(normalIds[corner])
			worstNormal = math.max(worstNormal, (normal - asVector3(primitive.normals[i])).Magnitude)
			local uv = primitive.uv0[i]
			worstUV = math.max(worstUV, (mesh:GetUV(uvIds[corner]) - Vector2.new(uv[1], uv[2])).Magnitude)
		end
	end
	assert(worstPosition <= 0.0001, "MeshPart vertex differs by " .. worstPosition .. " metres")
	assert(worstNormal <= 0.001 and worstUV <= 0.0001, "MeshPart normal or texture coordinate differs")
	return {
		material = part:GetAttribute("GreenwareMaterial"),
		two_sided = part.DoubleSided,
		color = {part.Color.R, part.Color.G, part.Color.B},
		opacity = 1 - part.Transparency,
		vertices = vertexCount,
		triangles = faceCount,
		max_position_error_m = worstPosition,
		max_normal_error = worstNormal,
		max_uv0_error = worstUV,
		min_studs = components(low),
		max_studs = components(high),
	}, low, high
end

local function importGreenware(plan)
	assert(game:GetService("RunService"):IsStudio(), "Open a local place in Roblox Studio")
	assert(game.PlaceId == 0 and game.GameId == 0, "Use an unpublished local place for this preview")
	assert(plan.schema == "greenware-roblox-1" and plan.metres_per_stud == 0.28, "Unknown Greenware plan")
	assert(#plan.primitives > 0 and #plan.primitives == plan.mesh_parts, "Invalid primitive count")
	local assetService = game:GetService("AssetService")
	local model = Instance.new("Model")
	model.Name = if plan.level == 0 then plan.asset else plan.asset .. "." .. plan.level
	local meshes = {}
	local ok, result = pcall(function()
		local parts, low, high = {}, nil, nil
		for i, primitive in ipairs(plan.primitives) do
			local mesh = assert(assetService:CreateEditableMesh(), "Studio could not allocate an EditableMesh")
			table.insert(meshes, mesh)
			local center, vertices, faces = fillMesh(mesh, primitive, plan.metres_per_stud)
			local part = assetService:CreateMeshPartAsync(Content.fromObject(mesh), {
				RenderFidelity = Enum.RenderFidelity.Precise,
				CollisionFidelity = Enum.CollisionFidelity.Box,
			})
			part.Parent = model
			part.Name = primitive.material .. "_" .. i
			part:SetAttribute("GreenwareMaterial", primitive.material)
			part.CFrame = CFrame.new(center)
			part.Anchored = true
			part.CanCollide = false
			part.CanTouch = false
			part.DoubleSided = primitive.two_sided
			part.Material = Enum.Material.SmoothPlastic
			part.Color = Color3.new(primitive.color[1], primitive.color[2], primitive.color[3])
			part.Transparency = 1 - primitive.opacity
			local measured, partLow, partHigh = readPart(part, primitive, vertices, faces, plan.metres_per_stud)
			table.insert(parts, measured)
			low = if low then low:Min(partLow) else partLow
			high = if high then high:Max(partHigh) else partHigh
		end
		local measuredSize = high - low
		assert(((measuredSize - asVector3(plan.size_studs)) * plan.metres_per_stud).Magnitude <= 0.0002,
			"Native bounds differ from the bundle")
		model.WorldPivot = CFrame.identity
		model:SetAttribute("GreenwareGeneration", plan.bundle_generation)
		model:SetAttribute("GreenwareLevel", plan.level)
		local receipt = {
			schema = "greenware-roblox-receipt-1",
			engine_version = version(),
			asset = plan.asset,
			level = plan.level,
			bundle_generation = plan.bundle_generation,
			glb_sha256 = plan.glb_sha256,
			mesh_parts = #model:GetChildren(),
			min_studs = components(low),
			max_studs = components(high),
			size_studs = components(measuredSize),
			parts = parts,
			skipped = plan.skipped,
		}
		assert(not workspace:FindFirstChild(model.Name), "Workspace already contains " .. model.Name)
		model.Parent = workspace
		return receipt
	end)
	if not ok then
		model:Destroy()
		for _, mesh in ipairs(meshes) do
			mesh:Destroy()
		end
		error(result, 0)
	end
	return model, result
end
