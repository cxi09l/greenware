-- Studio has a perspective viewport. The comparison sheet is orthographic.
-- Use Studio's own acceleration structure and the linked MeshPart objects for
-- the parallel rays. Read position, live colour, normals, paint, base maps and
-- transparency from the hit. No plan vertices, reference pictures or host rendering.
local function drawStudio(model, spec)
	local function vector(v) return Vector3.new(v[1],v[2],v[3]) end
	local function rgb(c) return Vector3.new(c.R,c.G,c.B) end
	local function lin(x) return if x <= .04045 then x/12.92 else ((x+.055)/1.055)^2.4 end
	local function channel(x)
		local y = if x <= .0031308 then x*12.92 else 1.055*x^(1/2.4)-.055
		return math.clamp(math.round(y*255),0,255)
	end
	local function neutral(c)
		-- Khronos PBR Neutral transfer, like the sheet
		local lo = math.min(c.X,c.Y,c.Z)
		local a = c - Vector3.one * (if lo < .08 then lo-6.25*lo*lo else .04)
		local hi = math.max(a.X,a.Y,a.Z)
		if hi <= .76 then return a end
		local shoulder = 1-.0576/(hi-.52)
		return (Vector3.one*shoulder):Lerp(a*(shoulder/hi),1/(1+.15*(hi-shoulder)))
	end
	local light = spec.light
	local sun = vector(light.sun).Unit
	local horizon = vector(light.sky.horizon)
	local sky, earth = vector(light.sky.up), vector(light.sky.down)
	local warm = vector(light.sun_colour) * light.sun_lambert
	local size = spec.size
	local images = {}
	local function readImage(part)
		local image = part.TextureContent.Object
		if not image then
			assert(not part:GetAttribute("GWImage"), "Missing Studio base colour image")
			return nil
		end
		if not images[image] then
			images[image] = {width=image.Size.X, height=image.Size.Y,
				pixels=image:ReadPixelsBuffer(Vector2.zero,image.Size)}
		end
		return images[image]
	end
	-- The GLB sampler repeats both axes. UV (0,0) lies on the upper-left corner,
	-- half a texel from the first pixel. Interpolate colours in linear light.
	local function colour(image, uv)
		local w, h = image.width, image.height
		local function pixel(i,j)
			local k = ((j%h)*w+i%w)*4
			local p = image.pixels
			return Vector3.new(lin(buffer.readu8(p,k)/255), lin(buffer.readu8(p,k+1)/255),
				lin(buffer.readu8(p,k+2)/255))
		end
		local x,y = uv.X*w-.5, uv.Y*h-.5
		local i,j = math.floor(x),math.floor(y)
		return pixel(i,j):Lerp(pixel(i+1,j),x-i):Lerp(pixel(i,j+1):Lerp(pixel(i+1,j+1),x-i),y-j)
	end
	local function content()
		local parts = {}
		for _, part in ipairs(model:GetDescendants()) do
			if not part:IsA("MeshPart") or part.Transparency==1 then continue end
			local mesh = assert(part.MeshContent.Object, "Mesh content is missing after the switch")
			local original, extent, c = part.MeshSize, part.Size, part.Color
			local scale = Vector3.new(if original.X==0 then 1 else extent.X/original.X,
				if original.Y==0 then 1 else extent.Y/original.Y, if original.Z==0 then 1 else extent.Z/original.Z)
			table.insert(parts,{mesh=mesh, cf=part.CFrame, scale=scale, size=extent, faces={},
				key=part:GetAttribute("GWKey"), level=part:GetAttribute("GreenwareLevel"),
				two=part.DoubleSided, neon=part.Material==Enum.Material.Neon,
				tint=Vector3.new(lin(c.R),lin(c.G),lin(c.B)),
				opacity=1-part.Transparency, painted=#mesh:GetColors()>0, image=readImage(part)})
		end
		return parts
	end
	local function surface(item,face)
		local cached = item.faces[face]
		if cached then return cached end
		local m = item.mesh
		local normals = m:GetFaceNormals(face)
		local colors = if item.painted then m:GetFaceColors(face) else {}
		local n,p = {},{}
		for i=1,3 do
			n[i] = item.cf:VectorToWorldSpace(m:GetNormal(normals[i])/item.scale).Unit
			p[i] = if colors[i] then rgb(m:GetColor(colors[i])) else Vector3.one
		end
		local v = m:GetFaceVertices(face)
		local a,b,c = m:GetPosition(v[1]),m:GetPosition(v[2]),m:GetPosition(v[3])
		local info={n=n, p=p, facing=(b-a):Cross(c-a)}
		if item.image then
			local ids = m:GetFaceUVs(face)
			info.uv = {m:GetUV(ids[1]),m:GetUV(ids[2]),m:GetUV(ids[3])}
		end
		item.faces[face] = info
		return info
	end
	local function environment(y)
		return horizon + (sky-earth)*(.5*y) + ((sky+earth)*.5-horizon)*(y*y)
	end
	local function shade(parts, hit, normal, albedo, eps, view)
		local direct = math.clamp(sun:Dot(normal),0,1)
		if direct>0 then
			local start = hit+normal*eps
			for _,p in ipairs(parts) do
				if p.opacity<.99 then continue end
				if p.mesh:RaycastLocal(p.cf:PointToObjectSpace(start)/p.scale,p.sun) then
					direct=0
					break
				end
			end
		end
		-- Studio supplies no roughness map here. Use a mid-rough dielectric
		-- and look-1's split-sum fit instead of a flat specular floor.
		local rough = .5
		local nv = math.clamp(normal:Dot(view),.0001,1)
		local k = 1-rough
		local a = math.min(k*k,2^(-9.28*nv))*k+.0425-.0275*rough
		local b, c = 1.04-.572*rough-1.04*a, .022*rough-.04+1.04*a
		local reflected = environment(2*nv*normal.Y-view.Y)
		local skySpec = reflected*((.04*b+c)*(1+.04*(1/(b+c)-1))/spec.sky_diffuse)
		local radiance = albedo*environment(normal.Y)+skySpec
		if direct>0 then
			local half = (view+sun).Unit
			local nh, vh = math.clamp(normal:Dot(half),0,1),math.clamp(view:Dot(half),0,1)
			local a2 = rough^4
			local d = a2/(math.pi*(nh*nh*(a2-1)+1)^2)
			local vis = .5/math.max(direct*math.sqrt(nv*nv*(1-a2)+a2)
				+ nv*math.sqrt(direct*direct*(1-a2)+a2),.0001)
			local fresnel = .04+.96*(1-vh)^5
			radiance += warm*direct*(albedo*(1-fresnel)+Vector3.one*(math.pi*d*vis*fresnel))
		end
		return neutral(radiance)
	end
	local function view(name, v, oblique)
		local parts = content()
		local drawnByKey = {}
		for _,p in ipairs(parts) do
			assert(p.level == model:GetAttribute("GreenwareLevel") and not drawnByKey[p.key],
				"Mixed or duplicate far-level geometry")
			drawnByKey[p.key] = #p.mesh:GetFaces()
		end
		local target, up = vector(v.target), vector(v.up)
		local eye, height = vector(v.eye), v.height
		if oblique then
			eye=target+Vector3.new(-.62,.51,1).Unit*v.radius*4
			up, height = Vector3.yAxis, v.radius*2.18
		end
		local back = (eye-target).Unit
		local right = up:Cross(back).Unit
		up = back:Cross(right)
		local stretch = size/height
		local reach, eps = v.radius*8, math.max(v.radius*.00005,.000002)
		local corner = eye+(up-right)*(height/2-.5/stretch)
		local pixels = buffer.create(size*size*4)
		local drawn, queries = 0,0
		-- A culled triangle may hide a visible face in this very same MeshPart.
		-- Stay on the original segment, with a small step in local ray units.
		local function visible(p,origin)
			local ray = p.ray
			local start, fraction = origin, 0
			for layer=1,64 do
				queries+=1
				local face,hit,bary = p.mesh:RaycastLocal(start,ray*(1-fraction))
				if not face then return nil end
				local data = surface(p,face)
				if p.two or data.facing:Dot(ray)<0 then return data,hit,bary end
				-- Studio can return the same surface at (or just behind) the
				-- new origin after rounding to Vector3. Always move forward
				-- from the farther of the hit and the last origin.
				local nextFraction = math.max(fraction,(hit-origin):Dot(ray)/ray:Dot(ray))+1e-7
				if nextFraction>=1 then return nil end
				local nextStart = origin+ray*nextFraction
				if nextStart==start then
					nextFraction+=1e-7
					if nextFraction>=1 then return nil end
					nextStart=origin+ray*nextFraction
					assert(nextStart~=start, "Studio could not advance past a backface")
				end
				start, fraction = nextStart, nextFraction
			end
			error("Studio reached 64 backfaces on a single mesh ray")
		end
		for _,p in ipairs(parts) do
			local half, r = p.size/2, p.cf
			local function bounds(axis)
				local localAxis = r:VectorToObjectSpace(axis)
				local extent = localAxis:Abs():Dot(half)
				local offset = (r.Position-target):Dot(axis)
				return math.floor((offset-extent)*stretch+size*.5)-1,math.ceil((offset+extent)*stretch+size*.5)+1
			end
			p.x1,p.x2 = bounds(right)
			p.y1,p.y2 = bounds(-up)
			p.start = r:PointToObjectSpace(corner) / p.scale
			p.dx = r:VectorToObjectSpace(right) / (stretch*p.scale)
			p.dy = r:VectorToObjectSpace(-up) / (stretch*p.scale)
			-- The four positions of a four-sample pixel, relative to its centre.
			p.offsets={(-p.dx-3*p.dy)/8,(3*p.dx-p.dy)/8,(-3*p.dx+p.dy)/8,(p.dx+3*p.dy)/8}
			p.ray = r:VectorToObjectSpace(-back*reach) / p.scale
			p.sun = r:VectorToObjectSpace(sun*reach) / p.scale
		end
		for y=0,size-1 do
			local active = {}
			for _,p in ipairs(parts) do
				if y>=p.y1 and y<=p.y2 then
					p.line=p.start+p.dy*y
					table.insert(active,p)
				end
			end
			for x=0,size-1 do
				local total, alpha, hits = Vector3.zero, 0, 0
				for index=1,4 do
					local chosen, best, info, coord, world
					for _,p in ipairs(active) do
						if x<p.x1 or x>p.x2 then continue end
						local data,hit,bary = visible(p,p.line+p.dx*x+p.offsets[index])
						if not data then continue end
						local position = p.cf:PointToWorldSpace(hit*p.scale)
						local d = (eye-position):Dot(back)
						if best and best<d then continue end
						chosen, best, info, coord, world = p,d,data,bary,position
					end
					if chosen then
						local function sample(t) return t[1]*coord.X+t[2]*coord.Y+t[3]*coord.Z end
						local n = sample(info.n).Unit
						if n:Dot(back)<0 then n = -n end
						local albedo = chosen.tint*sample(info.p)
						if chosen.image then albedo *= colour(chosen.image,sample(info.uv)) end
						-- Neon carries a display tint. Read the live material and
						-- colour without lighting the same emitter a second time.
						total += if chosen.neon then albedo else shade(parts,world,n,albedo,eps,(eye-world).Unit)
						alpha += chosen.opacity
						hits += 1
					end
				end
				if alpha > 0 then
					-- The sheet resolves against transparent black in linear light.
					-- The separate oblique picture gets its background in _pictures.
					local c = total/(if oblique then hits else 4)
					local at = (y*size+x)*4
					buffer.writeu8(pixels,at,channel(c.X))
					buffer.writeu8(pixels,at+1,channel(c.Y))
					buffer.writeu8(pixels,at+2,channel(c.Z))
					-- Resolve ties toward zero, as in look-1: two covered
					-- samples give 127, outside the strict majority mask.
					buffer.writeu8(pixels,at+3,math.ceil(255*alpha/4-.5))
					drawn+=1
				end
			end
			if y%32==31 then task.wait() end
		end
		output(name,pixels)
		return {name=name,hits=drawn,rays=queries,parts=#parts,triangles=drawnByKey}
	end
	local measured = {}
	local first=spec.views[1]
	table.insert(measured,view("picture",first,true))
	for _,v in ipairs(spec.views) do table.insert(measured,view(v.name,v,false)) end
	for k=1,model:GetAttribute("GreenwareLevels")-1 do
		GW.level(model,k)
		table.insert(measured,view("far"..k,first,false))
	end
	GW.level(model,0)
	return measured
end
