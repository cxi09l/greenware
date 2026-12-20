-- Local, editable Studio assets. Only package code runs. Stored data is JSON.
local GW = {}
local AssetService = game:GetService("AssetService")
local Encoding = game:GetService("EncodingService")
local Json = game:GetService("HttpService")
local M = 0.28
local CHUNK = 120000

local function localPlace()
	assert(game:GetService("RunService"):IsStudio() and game.PlaceId == 0 and game.GameId == 0,
		"Greenware requires an unpublished local Studio place")
end

local function digest(text)
	return (Encoding:ComputeStringHash(text, Enum.HashAlgorithm.Sha256):gsub(".", function(byte)
		return string.format("%02x",byte:byte())
	end))
end

-- A designer may edit a live mesh between imports. Its source plan and its
-- bounding box alone say nothing about those edits. Include topology, rest
-- positions, corner references, normals, paint, UVs and skin in the fingerprint.
local function fingerprint(mesh)
	local data = {}
	local function put(value) table.insert(data,value) end
	local function number(value) put(string.pack("<d",value)) end
	local function triple(v) put(string.pack("<fff",v.X,v.Y,v.Z)) end
	local function list(ids)
		number(#ids)
		for _,v in ipairs(ids) do number(v) end
	end
	local function ordered(ids)
		ids = table.clone(ids)
		table.sort(ids)
		list(ids)
		return ids
	end
	local bones = ordered(mesh:GetBones())
	for _,b in ipairs(bones) do
		put(string.pack("<s4",mesh:GetBoneName(b)))
		number(mesh:GetBoneParent(b) or -1)
		number(if mesh:GetBoneIsVirtual(b) then 1 else 0)
		list({mesh:GetBoneCFrame(b):GetComponents()})
	end
	for _,v in ipairs(ordered(mesh:GetVertices())) do
		triple(mesh:GetPosition(v))
		if #bones>0 then list(mesh:GetVertexBones(v)) list(mesh:GetVertexBoneWeights(v)) end
	end
	for _,n in ipairs(ordered(mesh:GetNormals())) do triple(mesh:GetNormal(n)) end
	for _,uv in ipairs(ordered(mesh:GetUVs())) do
		local v = mesh:GetUV(uv)
		put(string.pack("<ff",v.X,v.Y))
	end
	for _,c in ipairs(ordered(mesh:GetColors())) do
		local v = mesh:GetColor(c)
		put(string.pack("<ffff",v.R,v.G,v.B,mesh:GetColorAlpha(c)))
	end
	for _,f in ipairs(ordered(mesh:GetFaces())) do
		list(mesh:GetFaceVertices(f))
		list(mesh:GetFaceNormals(f))
		list(mesh:GetFaceUVs(f))
		list(mesh:GetFaceColors(f))
	end
	return digest(table.concat(data))
end

local function scaled(cf, scale)
	return cf + cf.Position * (scale-1)
end

local function keepData(model, payload)
	local data = Instance.new("Folder")
	data.Name = "GreenwareData"
	local zipped = Encoding:CompressBuffer(buffer.fromstring(payload), Enum.CompressionAlgorithm.Zstd, 3)
	local b64 = buffer.tostring(Encoding:Base64Encode(zipped))
	for i = 1, #b64, CHUNK do
		local piece = Instance.new("StringValue")
		piece.Name = string.format("%08d", i)
		piece.Value = b64:sub(i, i + CHUNK - 1)
		piece.Parent = data
	end
	data:SetAttribute("SHA256", digest(payload))
	data.Parent = model
end

local function uniqueChild(model, name, class)
	local found
	for _, child in ipairs(model:GetChildren()) do
		if child.Name == name then
			assert(not found and child:IsA(class), "Ambiguous " .. name .. ". Keep this placement and import separately.")
			found = child
		end
	end
	return assert(found, "Missing " .. name .. ". Keep this placement and import separately.")
end

local function contents(model)
	local data = uniqueChild(model, "GreenwareData", "Folder")
	local pieces = data:GetChildren()
	table.sort(pieces, function(a, b) return a.Name < b.Name end)
	local bytes = {}
	for i, v in ipairs(pieces) do
		assert(v:IsA("StringValue") and v.Name == string.format("%08d", (i-1)*CHUNK+1)
			and #v:GetChildren()==0 and not next(v:GetAttributes()), "Edited Greenware data")
		bytes[i] = v.Value
	end
	local decoded = Encoding:Base64Decode(buffer.fromstring(table.concat(bytes)))
	local payload = buffer.tostring(Encoding:DecompressBuffer(decoded, Enum.CompressionAlgorithm.Zstd))
	assert(digest(payload) == data:GetAttribute("SHA256"), "Damaged saved data. Keep the original and import another copy.")
	return payload
end

local function make(class, name, key, parent)
	local item = Instance.new(class)
	item.Name = name
	item:SetAttribute("GWKey", key)
	item.Parent = parent
	return item
end

local function index(model)
	local items = {}
	for _, item in ipairs(model:GetDescendants()) do
		local key = item:GetAttribute("GWKey")
		if key then
			assert(not items[key], "Duplicate generated item " .. key .. ". Keep this copy and import separately.")
			items[key] = item
		end
	end
	return items
end

local function invisible(p, where, size, collide)
	p.Size = size
	p.CFrame = where
	p.Anchored = true
	p.CanCollide = collide
	p.CanTouch = collide
	p.CanQuery = collide
	p.CastShadow = false
	p.Transparency = 1
	return p
end

local function pivot(model, where, key)
	local p = make("Part", "Pivot", key, model)
	invisible(p, where, Vector3.one * .02, false)
	model.PrimaryPart = p
	return p
end

local function alongX(at, axis)
	local u = if math.abs(axis.Y) > .95 then Vector3.zAxis else Vector3.yAxis
	local z = axis:Cross(u).Unit
	return CFrame.fromMatrix(at, axis.Unit, z:Cross(axis).Unit, z)
end

local function joint(parent, j)
	local key = "joint/" .. j.node
	local model = make("Model", j.node, key, parent)
	local frame = CFrame.new(table.unpack(j.frame))
	local part = pivot(model, frame, key .. "/pivot")
	local axis = asVector3(j.axis)
	local mount = alongX(Vector3.zero, axis)
	local a = make("Attachment", j.node .. "_fixed", key .. "/fixed", parent.PrimaryPart)
	local b = make("Attachment", j.node .. "_moving", key .. "/moving", part)
	a.CFrame = parent.PrimaryPart.CFrame:ToObjectSpace(frame * mount)
	b.CFrame = mount
	local hinge = j.kind == "hinge"
	local link = make(if hinge then "HingeConstraint" else "PrismaticConstraint", j.node, key .. "/link", part)
	link.Enabled = false -- anchored edit pose, driven explicitly with GW.move
	link.Attachment0 = a
	link.Attachment1 = b
	link.LimitsEnabled = true
	if hinge then
		link.LowerAngle, link.UpperAngle = j.limits[1], j.limits[2]
	else
		link.LowerLimit, link.UpperLimit = j.limits[1] / M, j.limits[2] / M
	end
	model:SetAttribute("GWTravel", 0)
	return model
end

local function skin(mesh, vertices, p, bones, center)
	local byName, byId = {}, {}
	for i, bone in ipairs(bones) do
		local parent = bone.parent and assert(byName[bone.parent])
		local cf = CFrame.new(table.unpack(bone.frame))
		cf = if parent then parent.frame:ToObjectSpace(cf) else cf - center
		local id = mesh:AddBone({Name=bone.name, ParentId=if parent then parent.id else nil,
			CFrame=cf, Virtual=false})
		byName[bone.name] = {id=id, frame=CFrame.new(table.unpack(bone.frame))}
		byId[i] = id
		assert(mesh:GetBoneName(id) == bone.name and mesh:GetBoneCFrame(id):FuzzyEq(cf, .00001),
			"Studio changed a bind frame")
		if parent then assert(mesh:GetBoneParent(id) == parent.id, "Wrong bone parent") end
	end
	local worst = 0
	for i, vertex in ipairs(vertices) do
		local ids, weights = {}, {}
		for j, w in ipairs(p.weights[i]) do
			if w > 0 then
				table.insert(ids, assert(byId[p.joints[i][j]+1]))
				table.insert(weights, w)
			end
		end
		mesh:SetVertexBones(vertex, ids)
		mesh:SetVertexBoneWeights(vertex, weights)
		local read, actual = mesh:GetVertexBones(vertex), mesh:GetVertexBoneWeights(vertex)
		assert(#read == #ids and #actual == #ids, "Studio lost a skin influence")
		for j, id in ipairs(ids) do
			local k = assert(table.find(read, id), "Studio changed a vertex bone")
			worst = math.max(worst, math.abs(weights[j] - actual[k]))
		end
	end
	assert(worst < .00001, "Studio changed skin weights")
	return worst
end

local function paint(mesh, p, faces)
	if not p.colors then return 0 end
	local colors = {}
	for i, rgba in ipairs(p.colors) do
		colors[i] = mesh:AddColor(Color3.new(rgba[1],rgba[2],rgba[3]), rgba[4] or 1)
	end
	for i, face in ipairs(faces) do
		local corner = {}
		for j=1,3 do corner[j] = colors[p.indices[(i-1)*3+j]+1] end
		mesh:SetFaceColors(face, corner)
		local observed = mesh:GetFaceColors(face)
		assert(#observed == 3, "Studio changed vertex paint")
		for j=1,3 do
			assert(observed[j] == corner[j], "Studio changed vertex paint")
		end
	end
	-- Inspect the IDs assigned to faces, excluding unused mesh defaults.
	for _, id in ipairs(colors) do
		local c = mesh:GetColor(id)
		if c.R ~= 1 or c.G ~= 1 or c.B ~= 1 or mesh:GetColorAlpha(id) ~= 1 then
			return #colors, false
		end
	end
	return #colors, true
end

-- Read the pixels back from the linked object, including their layout.
local function imageKey(image)
	local pixels = image:ReadPixelsBuffer(Vector2.zero, image.Size)
	return string.format("%dx%d/", image.Size.X, image.Size.Y) .. digest(buffer.tostring(pixels))
end

local function linkImage(part, key, maps, images)
	local image = images[key]
	if not image then
		local map = assert(maps[key], "Missing Studio base colour map")
		local size = Vector2.new(map.width, map.height)
		local pixels = Encoding:Base64Decode(buffer.fromstring(map.rgba))
		assert(buffer.len(pixels) == size.X*size.Y*4, "Wrong Studio image size")
		image = assert(AssetService:CreateEditableImage({Size=size}), "Studio could not allocate a base colour map")
		image:WritePixelsBuffer(Vector2.zero, size, pixels)
	end
	part.TextureContent = Content.fromObject(image)
	assert(part.TextureContent.Object == image, "Missing Studio texture link")
	if not images[key] then
		assert(imageKey(part.TextureContent.Object) == key, "Wrong Studio base colour pixels")
		images[key] = image
	end
	part:SetAttribute("GWImage", key)
end

local function buildPart(p, model, level, bones, boneParts, roles, maps, images)
	local mesh = assert(AssetService:CreateEditableMesh(), "Studio could not allocate a mesh")
	local center, vertices, faces = fillMesh(mesh, p, M)
	local worstWeight = if p.joints then skin(mesh, vertices, p, bones, center) else 0
	local painted, neutral = paint(mesh, p, faces)
	local part = AssetService:CreateMeshPartAsync(Content.fromObject(mesh), {
		RenderFidelity=Enum.RenderFidelity.Precise, CollisionFidelity=Enum.CollisionFidelity.Box})
	part.Name = p.material .. "_" .. tostring(level)
	part:SetAttribute("GWKey", "mesh/" .. p.key)
	part:SetAttribute("GreenwareLevel", level)
	part:SetAttribute("GreenwareRole", p.role)
	part:SetAttribute("GreenwareMaterial", p.material)
	part:SetAttribute("GreenwareSlot", p.outfit)
	part.CFrame = CFrame.new(center)
	part.Anchored = true
	part.CanCollide = false
	part.CanTouch = false
	part.DoubleSided = p.two_sided
	local custom = roles and roles:FindFirstChild(p.role)
	if custom then
		assert(custom:IsA("BasePart"), "Use a BasePart sample in ReplicatedStorage.GreenwareRoles for " .. p.role)
		part.Color = custom.Color
		part.Material = custom.Material
		part.MaterialVariant = custom.MaterialVariant
		part.Transparency = custom.Transparency
		part:SetAttribute("GreenwareProject", custom:GetFullName())
	else
		part.Color = Color3.new(table.unpack(p.color))
		part.Transparency = 1 - p.opacity
		part.Material = if p.neon then Enum.Material.Neon else Enum.Material.SmoothPlastic
		if p.base_map then linkImage(part, p.base_map, maps, images) end
	end
	part:SetAttribute("GWOpacity", 1 - part.Transparency)
	part.Parent = model
	if p.joints then
		assert(part.HasSkinnedMesh, "This Studio version did not link the rig")
		local own = {}
		for _, b in ipairs(bones) do
			local parent = if b.parent then own[b.parent] else part
			local bone = make("Bone", b.name, "bone/" .. p.key .. "/" .. b.name, parent)
			local world = CFrame.new(table.unpack(b.frame))
			bone.CFrame = (if b.parent then parent.WorldCFrame else part.CFrame):ToObjectSpace(world)
			own[b.name] = bone
			boneParts[b.name] = boneParts[b.name] or bone
		end
	end
	local report = readPart(part, p, vertices, faces, M)
	report.key = part:GetAttribute("GWKey"):sub(6)
	report.parent = part.Parent.Name
	report.name = part.Name
	report.outfit = part:GetAttribute("GreenwareSlot")
	report.role = part:GetAttribute("GreenwareRole")
	report.project = part:GetAttribute("GreenwareProject")
	report.surface = part.Material.Name
	report.max_weight_error = worstWeight
	report.paint_count = painted
	report.neutral_paint = neutral
	report.bones = #mesh:GetBones()
	report.values = {}
	for name, values in pairs(p.values) do
		assert(#values == #vertices, "Wrong vertex count for " .. name)
		local bufferValues = buffer.create(4 * #values)
		for k, x in ipairs(values) do buffer.writef32(bufferValues, 4*(k-1), x) end
		report.values[name] = digest(buffer.tostring(bufferValues))
	end
	return report
end

local function collider(c, parent)
	local key = "collision/" .. c.group
	local name = c.name or c.group
	local function solid(suffix, cf, size, kind)
		local part = make("Part", name .. suffix, key .. suffix, parent)
		part.Shape = kind
		return invisible(part, cf, size, true)
	end
	local main, caps = nil, {}
	if c.shape == "box" then
		local frame = CFrame.fromMatrix(asVector3(c.center) / M, asVector3(c.axes[1]),
			asVector3(c.axes[2]), asVector3(c.axes[3]))
		main = solid("", frame, asVector3(c.size) / M, Enum.PartType.Block)
	elseif c.shape == "capsule" then
		local frame = alongX(asVector3(c.center) / M, asVector3(c.axis))
		local length, diam = c.length / M, 2 * c.radius / M
		main = solid("", frame, Vector3.new(length,diam,diam), Enum.PartType.Cylinder)
		for i, side in ipairs({-1,1}) do
			local cap = solid("_cap" .. i, frame * CFrame.new(side * length / 2,0,0), Vector3.one*diam, Enum.PartType.Ball)
			table.insert(caps, {form=cap.Shape.Name, size=components(cap.Size), center=components(cap.Position),
				hidden=cap.Transparency==1, collidable=cap.CanCollide, parent=cap.Parent.Name})
		end
	else
		assert(c.shape == "hull", "Unknown collision shape")
		local mesh = assert(AssetService:CreateEditableMesh(), "Studio could not allocate a hull")
		local low, high = asVector3(c.points[1]), asVector3(c.points[1])
		for _, row in ipairs(c.points) do
			low, high = low:Min(asVector3(row)), high:Max(asVector3(row))
		end
		local center = (low + high)/(2*M)
		local v = {}
		for i, p in ipairs(c.points) do v[i] = mesh:AddVertex(asVector3(p)/M - center) end
		for i=1,#c.triangles,3 do
			mesh:AddTriangle(v[c.triangles[i]+1], v[c.triangles[i+1]+1], v[c.triangles[i+2]+1])
		end
		main = AssetService:CreateMeshPartAsync(Content.fromObject(mesh), {CollisionFidelity=Enum.CollisionFidelity.Hull})
		main.Name = name
		main:SetAttribute("GWKey",key)
		invisible(main, CFrame.new(center), main.Size, true)
		main.Parent = parent
	end
	main:SetAttribute("GreenwareCollider", c.shape)
	for _, p in ipairs(parent:GetChildren()) do
		local id = p:GetAttribute("GWKey")
		if id == key or id == key .. "_cap1" or id == key .. "_cap2" then
			p:SetAttribute("GWBone", c.bone)
		end
	end
	return {name=main.Name, shape=main:GetAttribute("GreenwareCollider"), group=c.group, caps=caps,
		parent=main.Parent.Name, bone=main:GetAttribute("GWBone"),
		frame={main.CFrame:GetComponents()}, size=components(main.Size), collidable=main.CanCollide,
		hidden=main.Transparency == 1, form=if main:IsA("Part") then main.Shape.Name else main.CollisionFidelity.Name}
end

function GW.level(model, number)
	assert(number >= 0 and number < model:GetAttribute("GreenwareLevels") and number%1 == 0, "Unknown far level")
	local old = model:GetAttribute("GreenwareLevel")
	for _, part in ipairs(model:GetDescendants()) do
		local level = part:GetAttribute("GreenwareLevel")
		if level ~= nil and part:IsA("MeshPart") then
			if level == old then part:SetAttribute("GWOpacity", 1 - part.Transparency) end
			part.Transparency = if level == number then 1 - part:GetAttribute("GWOpacity") else 1
		end
	end
	model:SetAttribute("GreenwareLevel", number)
	return number
end

function GW.choose(model, distanceStuds, lines, verticalFov)
	local cutoff = model:GetAttribute("GWDetailPixels")
	local focal = 0.5 * lines / math.tan(math.rad(verticalFov / 2))
	local number = 0
	for k=1,model:GetAttribute("GreenwareLevels")-1 do
		local d = model:GetAttribute("GWDetail" .. k)
		if distanceStuds * M * cutoff < d * model:GetScale() * focal then break end
		number = k
	end
	if number ~= model:GetAttribute("GreenwareLevel") then GW.level(model,number) end
	return number
end

function GW.watch(model)
	local connection
	connection = game:GetService("RunService").RenderStepped:Connect(function()
		if not model.Parent then connection:Disconnect() return end
		local cam = workspace.CurrentCamera
		if cam and cam.ViewportSize.Y > 0 then
			GW.choose(model, (model:GetPivot().Position-cam.CFrame.Position).Magnitude,
				cam.ViewportSize.Y, cam.FieldOfView)
		end
	end)
	return connection
end

local function jointMotion(hinge, axis, travel)
	return if hinge then CFrame.fromAxisAngle(axis, math.rad(travel)) else CFrame.new(axis*(travel/M))
end

local function checkedAxis(link)
	local attachment = link.Attachment1
	local axis = attachment:GetAttribute("GWRest").RightVector
	assert(attachment.Axis:FuzzyEq(axis,.00001),
		"Changed joint axis on " .. link.Name .. ". Restore the original axis or import separately.")
	return axis
end

-- Rebuild each authored pose in the unscaled asset frame. Conjugating an
-- increment by the previous stored pivot amplifies CFrame roundoff on every
-- call, including a return to zero. Game edits belong only to the live objects.
local function rememberPose(model, node, items)
	local cache = {[model]=CFrame.identity}
	local function motion(owner)
		if cache[owner] then return cache[owner] end
		local parent = motion(owner.Parent)
		local travel = owner:GetAttribute("GWTravel")
		if travel and travel ~= 0 then
			local link = items[owner:GetAttribute("GWKey") .. "/link"]
			local origin = owner.PrimaryPart:GetAttribute("GWRest")
			local axis = link.Attachment1:GetAttribute("GWRest").RightVector
			local move = jointMotion(link:IsA("HingeConstraint"),axis,travel)
			parent = parent * origin * move * origin:Inverse()
		end
		cache[owner] = parent
		return parent
	end
	for _,obj in ipairs(node:GetDescendants()) do
		if not obj:IsA("BasePart") then continue end
		local rest = obj:GetAttribute("GWRest")
		if rest then
			local frame = motion(obj.Parent)
			obj:SetAttribute("GWPlacement", if frame == CFrame.identity then nil else frame * rest)
		end
	end
end

function GW.move(model, name, value)
	local items = index(model)
	local key = "joint/" .. name
	local node = assert(items[key], "Missing joint " .. name)
	local link = items[key .. "/link"]
	local hinge = link:IsA("HingeConstraint")
	local scale = model:GetScale()
	local low = if hinge then link.LowerAngle else link.LowerLimit*M/scale
	local high = if hinge then link.UpperAngle else link.UpperLimit*M/scale
	local travel = math.clamp(value, low, high)
	local delta = travel - node:GetAttribute("GWTravel")
	local axis = checkedAxis(link)
	local move = jointMotion(hinge, axis, delta)
	node:PivotTo((node:GetPivot() * scaled(move,scale)):Orthonormalize())
	node:SetAttribute("GWTravel", travel)
	rememberPose(model,node,items)
	return travel
end

function GW.pose(model, name, transform)
	local found = 0
	local parts, previous = {}, {}
	for _, bone in ipairs(model:GetDescendants()) do
		if bone:IsA("Bone") and bone:GetAttribute("GWKey") then
			previous[bone.Name] = bone.TransformedWorldCFrame
		end
	end
	for _, bone in ipairs(model:GetDescendants()) do
		if bone:IsA("Bone") and bone:GetAttribute("GWKey") then
			if bone.Name == name then
				bone.Transform = transform
				found += 1
			end
			parts[bone.Name] = bone
		end
	end
	assert(found > 0, "Unknown bone " .. name)
	for _, proxy in ipairs(model:GetDescendants()) do
		local b = parts[proxy:GetAttribute("GWBone")]
		if b then
			proxy.CFrame = b.TransformedWorldCFrame * previous[b.Name]:ToObjectSpace(proxy.CFrame)
		end
	end
	return found
end

local function savedPlan(model)
	uniqueChild(model, "Greenware", "ModuleScript")
	local payload = contents(model)
	local plan = Json:JSONDecode(payload)
	assert(plan.asset == model:GetAttribute("GreenwareAsset") and plan.generation == model:GetAttribute("GreenwareGeneration"),
		"Prior data is from a different generation")
	return plan, payload
end

function GW.gameplayJSON(model)
	local plan = savedPlan(model)
	return plan.gameplay_json or "{}"
end

function GW.values(model, part)
	assert(part:IsDescendantOf(model), "Choose a mesh under this asset")
	local plan = savedPlan(model)
	local level = part:GetAttribute("GreenwareLevel")
	for _, p in ipairs(plan.levels[level+1].primitives) do
		if part:GetAttribute("GWKey") == "mesh/" .. p.key then return p.values end
	end
	error("This mesh does not belong to the saved asset")
end

function GW.socket(model, name)
	local a = assert(index(model)["socket/" .. name], "Unknown attachment " .. name)
	if a.Parent:IsA("Bone") then return a.Parent.TransformedWorldCFrame * a.CFrame end
	return a.WorldCFrame
end

local function construct(plan, model, roles)
	local asset = plan.asset
	assert(plan.schema == "greenware-studio-1" and #plan.levels > 0, "Unsupported Greenware asset")
	model.Name = asset
	pivot(model, CFrame.identity, "origin")
	model:SetAttribute("GreenwareAsset", asset)
	model:SetAttribute("GreenwareGeneration", plan.generation)
	model:SetAttribute("GreenwareLevels", #plan.levels)
	model:SetAttribute("GWDetailPixels", plan.detail_px)
	local frames, boneParts, images = {[asset]=model}, {}, {}
	local report = {schema="greenware-studio-receipt-1", engine_version=version(), asset=model.Name, role_list={},
		bundle_generation=plan.generation, levels={}, sockets={}, collision={}, joints={}, switches={}, skipped=plan.skipped}
	if roles then
		for _, part in ipairs(roles:GetChildren()) do
			if part:IsA("BasePart") then
				assert(not report.role_list[part.Name], "Duplicate project material role " .. part.Name)
				report.role_list[part.Name] = part.Material.Name
			end
		end
	end
	for _, j in ipairs(plan.joints) do
		frames[j.node] = joint(assert(frames[j.parent]), j)
	end
	for k, level in ipairs(plan.levels) do
		assert(level.asset == asset and level.bundle_generation == plan.generation and level.level == k-1,
			"Mixed Greenware revisions")
		if k < #plan.levels then model:SetAttribute("GWDetail" .. k, assert(level.detail_m)) end
		local parts, low, high = {}, nil, nil
		for _, p in ipairs(level.primitives) do
			local row = buildPart(p, assert(frames[p.node or asset]), k-1, plan.bones, boneParts,
				roles, plan.base_maps, images)
			table.insert(parts, row)
			low = if low then low:Min(asVector3(row.min_studs)) else asVector3(row.min_studs)
			high = if high then high:Max(asVector3(row.max_studs)) else asVector3(row.max_studs)
		end
		assert(#parts == level.mesh_parts and ((high-low-asVector3(level.size_studs))*M).Magnitude < .0002,
			"Native bounds differ from the bundle")
		table.insert(report.levels, {schema="greenware-roblox-receipt-1",asset=asset, level=k-1,
			engine_version=version(), bundle_generation=plan.generation, glb_sha256=level.glb_sha256,
			mesh_parts=#parts, min_studs=components(low), max_studs=components(high), size_studs=components(high-low),
			parts=parts})
	end
	for _, c in ipairs(plan.collision) do
		table.insert(report.collision, collider(c, assert(frames[c.node or asset])))
	end
	for _, s in ipairs(plan.sockets) do
		local owner = boneParts[s.parent] or frames[s.parent].PrimaryPart
		local a = make("Attachment", s.name, "socket/" .. s.name, owner)
		a.CFrame = (if owner:IsA("Bone") then owner.WorldCFrame else owner.CFrame):ToObjectSpace(CFrame.new(table.unpack(s.frame)))
		local parent = if owner:IsA("Bone") then owner.Name else owner.Parent.Name
		table.insert(report.sockets, {name=a.Name, parent=parent, frame={a.WorldCFrame:GetComponents()}})
	end
	local items = index(model)
	-- Capture the authored pivots and axes before the first endpoint check.
	for _, v in pairs(items) do
		if v:IsA("BasePart") or v:IsA("Attachment") then v:SetAttribute("GWRest",v.CFrame) end
	end
	for _, j in ipairs(plan.joints) do
		local node = frames[j.node]
		local link = items["joint/"..j.node.."/link"]
		local hinge = link:IsA("HingeConstraint")
		local limits = if hinge then {link.LowerAngle,link.UpperAngle} else {link.LowerLimit*M,link.UpperLimit*M}
		local info = {node=node.Name,parent=node.Parent.Name,kind=if hinge then "hinge" else "slide",
			limits=limits,frame={node:GetPivot():GetComponents()},moved={}}
		for _, limit in ipairs(limits) do
			GW.move(model, j.node, limit)
			local landed = {}
			for key, obj in pairs(items) do
				if obj:IsDescendantOf(node) and (obj:IsA("BasePart") or key:sub(1,7) == "socket/") then
					local cf = if obj:IsA("Attachment") then obj.WorldCFrame else obj.CFrame
					landed[key] = {cf:GetComponents()}
				end
			end
			table.insert(info.moved, landed)
			GW.move(model,j.node,0)
		end
		table.insert(report.joints, info)
	end
	for k=1,#plan.levels-1 do
		local distance = model:GetAttribute("GWDetail" .. k)*540 / math.tan(math.rad(30)) / plan.detail_px
		local before = GW.choose(model, distance*.999/M,1080,60)
		local after = GW.choose(model, distance*1.001/M,1080,60)
		table.insert(report.switches,{distance,before,after})
	end
	GW.level(model,0)
	for _, v in pairs(items) do
		if v:IsA("BasePart") then
			v:SetAttribute("GWSize", v.Size)
			if v:IsA("MeshPart") then
				v:SetAttribute("GWContent", fingerprint(v.MeshContent.Object))
			elseif v:IsA("Part") then
				v:SetAttribute("GWForm", v.Shape.Name)
			end
			if v:GetAttribute("GreenwareLevel") then
				v:SetAttribute("GWColor",v.Color)
				v:SetAttribute("GWDouble",v.DoubleSided)
				v:SetAttribute("GWMaterial",v.Material.Name)
				v:SetAttribute("GWVariant",v.MaterialVariant)
				v:SetAttribute("GWAlpha",v:GetAttribute("GWOpacity"))
			end
		elseif v:IsA("HingeConstraint") then
			v:SetAttribute("GWLower",v.LowerAngle)
			v:SetAttribute("GWUpper",v.UpperAngle)
		elseif v:IsA("PrismaticConstraint") then
			v:SetAttribute("GWLower",v.LowerLimit)
			v:SetAttribute("GWUpper",v.UpperLimit)
		end
	end
	return report
end

-- The staged parts may not describe the original placement after an update.
-- Read final links by structural key, including project textures and clears.
local function inspectImages(model, report)
	local parts, checked = index(model), {}
	for _, level in ipairs(report.levels) do
		for _, row in ipairs(level.parts) do
			local part = assert(parts["mesh/" .. row.key], "Missing live Studio part")
			local texture, tag = part.TextureContent, part:GetAttribute("GWImage")
			if tag then
				local image = assert(texture.Object, "Missing live Studio image")
				checked[image] = checked[image] or imageKey(image)
				assert(checked[image] == tag, "Wrong live Studio base colour pixels")
				row.base_map, row.base_map_source = checked[image], "generated"
			elseif texture.SourceType ~= Enum.ContentSourceType.None then
				row.base_map_source = "project"
			elseif part:GetAttribute("GWImageOff") then
				row.base_map_source = "cleared"
			elseif part:GetAttribute("GreenwareProject") then
				row.base_map_source = "project"
			end
		end
	end
end

local function closeColour(a, b)
	return b and math.max(math.abs(a.R-b.R), math.abs(a.G-b.G), math.abs(a.B-b.B)) <= 1/255
end

-- Every generated item has a structural key. The project owns its instance,
-- references, names, children, transform edits and material overrides.
local function reconcile(old, staged, restore, inspect)
	local before, after = index(old), index(staged)
	local checked, keepTexture = {}, {}
	local scale = old:GetScale()
	local root = old:GetPivot()
	local reason = ". Keep the existing placement and import this revision into a blank place separately."
	assert(old.PrimaryPart == before.origin, "Changed Greenware pivot" .. reason)
	for key, nextItem in pairs(after) do
		local item = before[key]
		assert(item and item.ClassName == nextItem.ClassName and
			(item.Parent == old and nextItem.Parent == staged or
			 before[nextItem.Parent:GetAttribute("GWKey")] == item.Parent),
			"Changed or missing generated item " .. key .. reason)
		if item:IsA("MeshPart") then
			local content = item.MeshContent
			assert(content.SourceType == Enum.ContentSourceType.None or
				(content.SourceType == Enum.ContentSourceType.Object and content.Object and
				item:GetAttribute("GWContent") == fingerprint(content.Object)),
				"Local mesh edits on " .. key .. reason)
			local texture, tag = item.TextureContent, item:GetAttribute("GWImage")
			if tag and texture.SourceType == Enum.ContentSourceType.Object then
				local image = assert(texture.Object, "Missing local texture" .. reason)
				checked[image] = checked[image] or imageKey(image)
				assert(checked[image] == tag, "Local texture edits on " .. key .. reason)
			elseif texture.SourceType ~= Enum.ContentSourceType.None
				or (restore and item:GetAttribute("GreenwareProject")) then
				-- An external texture or a project surface belongs to the game.
				keepTexture[item] = "project"
			elseif item:GetAttribute("GWImageOff") or (tag and content.SourceType ~= Enum.ContentSourceType.None) then
				-- Clearing a map on a live mesh is an edit. After reopening, Studio
				-- forgets both object links, so remember that edit separately.
				keepTexture[item] = "cleared"
			end
		elseif item:IsA("Part") then
			assert(item.Shape.Name==item:GetAttribute("GWForm") and item.Shape==nextItem.Shape, "Changed shape " .. key .. reason)
		elseif item:IsA("HingeConstraint") or item:IsA("PrismaticConstraint") then
			local lo,hi
			if item:IsA("HingeConstraint") then
				lo,hi = item.LowerAngle,item.UpperAngle
			else
				lo,hi = item.LowerLimit/scale,item.UpperLimit/scale
			end
			assert(math.abs(lo-item:GetAttribute("GWLower"))<.00001 and math.abs(hi-item:GetAttribute("GWUpper"))<.00001 and
				item.Attachment0 == before[nextItem.Attachment0:GetAttribute("GWKey")] and
				item.Attachment1 == before[nextItem.Attachment1:GetAttribute("GWKey")], "Changed constraint " .. key .. reason)
			if not restore then checkedAxis(item) end
		elseif item:IsA("Model") then
			assert(item.PrimaryPart==before[nextItem.PrimaryPart:GetAttribute("GWKey")], "Changed joint pivot " .. key .. reason)
			local value = item:GetAttribute("GWTravel")
			assert(value == GW.move(staged, nextItem.Name, value), "The saved joint lies outside its new limits" .. reason)
		end
	end
	for key in pairs(before) do assert(after[key], "Revision would remove " .. key .. reason) end
	local level = old:GetAttribute("GreenwareLevel")
	GW.level(staged, level)
	staged:ScaleTo(scale)
	-- All yielding work is over. Keep an undo record for unexpected engine errors.
	local undo = {}
	local function assign(item, property, value)
		local was = item[property]
		table.insert(undo,function() item[property] = was end)
		item[property] = value
	end
	local function attribute(item, name, value)
		local was = item:GetAttribute(name)
		table.insert(undo,function() item:SetAttribute(name,was) end)
		item:SetAttribute(name,value)
	end
	local backups = {}
	local function apply()
		for key, item in pairs(before) do
			local nextItem = after[key]
			-- Retain the last value actually applied to each edited property.
			-- An intervening revision can happen to match the game's edit.
			local keep = {}
			if item:IsA("MeshPart") and (not restore or item.MeshContent.SourceType == Enum.ContentSourceType.None) then
				local backup = assert(item:Clone(), "Non-archivable mesh " .. key .. reason)
				table.insert(backups,backup)
				local texture, double = item.TextureContent, item.DoubleSided
				table.insert(undo,function()
					item:ApplyMesh(backup)
					item.TextureContent = texture
					item.DoubleSided = double
				end)
				item:ApplyMesh(nextItem)
				local target = if keepTexture[item] then texture else nextItem.TextureContent
				if item.TextureContent ~= target then item.TextureContent = target end
				assert(item.TextureContent == target, "Texture revision was not installed")
				attribute(item,"GWImageOff",keepTexture[item] == "cleared" or nil)
				attribute(item,"GWImage",if keepTexture[item] then nil else nextItem:GetAttribute("GWImage"))
				if double ~= item:GetAttribute("GWDouble") then
					item.DoubleSided = double
					keep.GWDouble = true
				end
				assert(item.MeshContent.Object == nextItem.MeshContent.Object, "Mesh revision was not installed")
				attribute(item,"GWContent",nextItem:GetAttribute("GWContent"))
			elseif restore and keepTexture[item] then
				-- A restore on a live mesh can record a project edit before saving.
				attribute(item,"GWImageOff",keepTexture[item] == "cleared" or nil)
				attribute(item,"GWImage",nil)
			end
			if restore then continue end
			if item:IsA("BasePart") then
				local rest = scaled(item:GetAttribute("GWPlacement") or item:GetAttribute("GWRest"),scale)
				local localEdit = rest:ToObjectSpace(root:ToObjectSpace(item.CFrame))
				local size = item.Size / (item:GetAttribute("GWSize") * scale)
				assign(item,"CFrame",root * nextItem.CFrame * localEdit)
				assign(item,"Size",nextItem.Size * size)
				if item:GetAttribute("GreenwareLevel") ~= nil then
					local opacity = item:GetAttribute("GWOpacity")
					if item:GetAttribute("GreenwareLevel") == level then opacity = 1 - item.Transparency end
					keep.GWColor = not closeColour(item.Color,item:GetAttribute("GWColor"))
					keep.GWMaterial = item.Material.Name ~= item:GetAttribute("GWMaterial")
					keep.GWVariant = item.MaterialVariant ~= item:GetAttribute("GWVariant")
					keep.GWAlpha = math.abs(opacity - item:GetAttribute("GWAlpha")) >= .00001
					if not keep.GWColor then assign(item,"Color",nextItem.Color) end
					if not keep.GWMaterial then assign(item,"Material",nextItem.Material) end
					if not keep.GWVariant then assign(item,"MaterialVariant",nextItem.MaterialVariant) end
					if not keep.GWAlpha then opacity = nextItem:GetAttribute("GWAlpha") end
					attribute(item,"GWOpacity",opacity)
					assign(item,"Transparency",if item:GetAttribute("GreenwareLevel") == level then 1 - opacity else 1)
				end
			elseif item:IsA("Attachment") then
				local initial = scaled(item:GetAttribute("GWRest"),scale)
				assign(item,"CFrame",nextItem.CFrame * initial:ToObjectSpace(item.CFrame))
			elseif item:IsA("HingeConstraint") then
				assign(item,"LowerAngle",nextItem.LowerAngle)
				assign(item,"UpperAngle",nextItem.UpperAngle)
			elseif item:IsA("PrismaticConstraint") then
				assign(item,"LowerLimit",nextItem.LowerLimit)
				assign(item,"UpperLimit",nextItem.UpperLimit)
			end
			for _, name in ipairs({"GWRest","GWSize","GWColor","GWMaterial","GWVariant","GWAlpha","GWDouble",
				"GWPlacement","GreenwareRole","GreenwareProject","GWLower","GWUpper","GWBone","GWForm"}) do
				if not keep[name] then attribute(item,name,nextItem:GetAttribute(name)) end
			end
		end
		if not restore then
			for k,v in pairs(staged:GetAttributes()) do
				if k ~= "GreenwareLevel" then attribute(old,k,v) end
			end
			local data = uniqueChild(old, "GreenwareData", "Folder")
			local fresh = uniqueChild(staged, "GreenwareData", "Folder")
			assign(data,"Parent",nil)
			assign(data,"Parent",staged)
			assign(fresh,"Parent",old)
		end
		inspect(old)
	end
	local ok, why = pcall(apply)
	if not ok then
		for k = #undo,1,-1 do undo[k]() end
	end
	for _, b in ipairs(backups) do b:Destroy() end
	if not ok then error(why,0) end
end

local function prepare(payload, roles)
	local plan = Json:JSONDecode(payload)
	local model = Instance.new("Model")
	local ok, report = pcall(construct, plan, model, roles)
	if not ok then model:Destroy() error(report,0) end
	return model,report
end

function GW.restore(model)
	localPlace()
	local saved, payload = savedPlan(model)
	local staged, report = prepare(payload,nil)
	report.gameplay_sha256 = digest(saved.gameplay_json or "{}")
	local ok,why = pcall(reconcile,model,staged,true,function(target) inspectImages(target,report) end)
	staged:Destroy()
	if not ok then error(why,0) end
	return report
end

function GW.import(payload, source, previous)
	localPlace()
	local model, report = prepare(payload, game:GetService("ReplicatedStorage"):FindFirstChild("GreenwareRoles"))
	local function inspect(target)
		inspectImages(target,report)
		local saved, stored = savedPlan(target)
		assert(stored == payload, "The saved data differs from the supplied revision")
		report.plan_sha256 = digest(stored)
		report.gameplay_sha256 = digest(saved.gameplay_json or "{}")
		report.placement = assert(target:GetAttribute("GreenwareId"), "Missing placement identity")
	end
	local ok, chosen = pcall(function()
		local matches = {}
		if previous then
			table.insert(matches, previous)
		else
			for _, obj in ipairs(workspace:GetDescendants()) do
				if obj:IsA("Model") and obj:GetAttribute("GreenwareAsset") == model.Name then
					table.insert(matches, obj)
				end
			end
		end
		assert(#matches < 2, "Multiple placements. Pass the specific model as the third argument to GW.import.")
		local prior = matches[1]
		keepData(model,payload)
		if not prior then
			assert(not workspace:FindFirstChild(model.Name), "Workspace already has that name. Rename the other object first.")
			local module = Instance.new("ModuleScript")
			module.Name = "Greenware"
			module.Source = source
			module.Parent = model
			model:SetAttribute("GreenwareId", Json:GenerateGUID(false))
			inspect(model)
			model.Parent = workspace
			return model
		end
		assert(prior:GetAttribute("GreenwareAsset") == model.Name and prior:IsDescendantOf(workspace),
			"Choose a placement of the same asset")
		savedPlan(prior)
		assert(prior.Greenware.Source == source, "Edited or older helper. Keep this placement and import separately.")
		reconcile(prior,model,false,inspect)
		return prior
	end)
	if not ok or chosen ~= model then model:Destroy() end
	if not ok then error(chosen,0) end
	return chosen, report
end
return GW
