-- Appended to a prepared Greenware script, running in the helper's empty local place.
local model = assert(workspace:FindFirstChildWhichIsA("Model"), "Missing the imported model")
local frame, size = model:GetBoundingBox()
local camera = workspace.CurrentCamera
local direction = Vector3.new(2.4, 1.7, 3.2).Unit
local view = CFrame.lookAt(Vector3.zero, -direction)
local viewport = camera.ViewportSize
local side = math.min(viewport.X, viewport.Y, 1024)
assert(side > 0, "Studio has no viewport")
local focal = viewport.Y / side / math.tan(math.rad(34 / 2))
local distance = 0.5
for x = -1, 1, 2 do
	for y = -1, 1, 2 do
		for z = -1, 1, 2 do
			local offset = frame:VectorToWorldSpace(Vector3.new(x, y, z) * size / 2)
			local v = view:VectorToObjectSpace(offset)
			distance = math.max(distance, v.Z + 1.18 * focal * math.max(math.abs(v.X), math.abs(v.Y)))
		end
	end
end
camera.CameraType = Enum.CameraType.Scriptable
camera.FieldOfViewMode = Enum.FieldOfViewMode.Vertical
camera.FieldOfView = 34
camera.Focus = CFrame.new(frame.Position)
camera.CFrame = CFrame.lookAt(frame.Position + direction * distance, frame.Position)
local lighting = game:GetService("Lighting")
lighting.Brightness = 2.5
lighting.ClockTime = 14
lighting.Ambient = Color3.fromRGB(145, 145, 145)
lighting.OutdoorAmbient = Color3.fromRGB(160, 160, 160)
task.wait(1.5)

local uri
game:GetService("CaptureService"):CaptureScreenshot(function(ready)
	uri = ready
end)
local deadline = os.clock() + 12
repeat
	task.wait(0.1)
until uri or os.clock() >= deadline
assert(uri, "Studio did not return a viewport capture")
local image = assert(game:GetService("AssetService"):CreateEditableImageAsync(Content.fromUri(uri)))
side = math.min(image.Size.X, image.Size.Y, 1024)
local origin = Vector2.new(math.floor((image.Size.X - side) / 2), math.floor((image.Size.Y - side) / 2))
local pixels = image:ReadPixelsBuffer(origin, Vector2.new(side, side))
image:Destroy()
print("GREENWARE_RGBA_SIZE " .. side)
local encoded = buffer.tostring(game:GetService("EncodingService"):Base64Encode(pixels))
for start = 1, #encoded, 1400 do
	print("GREENWARE_RGBA_PART " .. encoded:sub(start, start + 1399))
end
