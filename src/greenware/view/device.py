"""The two offscreen passes and the device that actually submits them."""

from __future__ import annotations

from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from threading import RLock
from typing import NamedTuple

import numpy as np
from PIL import Image
import wgpu

from greenware.errors import DeviceLost, GreenwareError
from greenware.view.textures import smaller

SIZE = 256
SUN = np.array([-0.55, 0.94, 0.65])
SUN /= np.linalg.norm(SUN)
# look-1's light, in one place: the sheet's shader takes these numbers (shader_source) and the matrix hands the same
# to each engine for the sheet's views (look1_light, matrix/sheet.py).
SUN_COLOUR = (1.0, 1.0, 1.0)
SUN_STRENGTH = 2.8  # the sun's term in look.wgsl: (diffuse/pi + specular) * n.l * SUN_STRENGTH
SKY_DIFFUSE = 0.74  # the sky's diffuse term: albedo * the sky picture blurred to SKY_DIFFUSE_LOD, along n, * this
SKY_DIFFUSE_LOD = 3.5
TONE = "Khronos PBR Neutral, on linear Rec.709, then the sRGB transfer to 8 bits"


def shader_source() -> str:
    """look.wgsl with look-1's light filled in from the constants above."""
    text = Path(__file__).with_name("look.wgsl").read_text("utf-8")
    for name, value in (("SUN_STRENGTH", SUN_STRENGTH), ("SKY_DIFFUSE_LOD", SKY_DIFFUSE_LOD),
                        ("SKY_DIFFUSE", SKY_DIFFUSE)):
        text = text.replace(f"__{name}__", repr(float(value)))
    return Path(__file__).with_name("behaviours.wgsl").read_text("utf-8") + "\n" + text


def _sky_chain() -> list:
    """The sky picture's mip chain, as Renderer.texture makes it (box halving)."""
    picture = sky_picture()
    chain = [picture]
    for _ in range(int(SKY_DIFFUSE_LOD) + 1):
        picture = picture.resize((max(1, picture.width // 2), max(1, picture.height // 2)), Image.Resampling.BOX)
        chain.append(picture)
    return chain


def sky_diffuse(direction) -> np.ndarray:
    """The sheet's sky term for a surface facing `direction` (GLB frame, linear light): what look.wgsl multiplies the
    albedo by, from the sky picture's own mip chain sampled as the shader samples it (u repeats, v clamps)."""
    chain = _sky_chain()
    d = np.asarray(direction, dtype=np.float64)
    d = d / np.linalg.norm(d)
    u = np.arctan2(d[2], d[0]) / (2 * np.pi) + 0.5
    v = np.arccos(np.clip(d[1], -1.0, 1.0)) / np.pi

    def sample(level):
        a = np.asarray(chain[level], dtype=np.float64)[..., :3] / 255.0
        h, w, _ = a.shape
        x, y = u * w - 0.5, v * h - 0.5
        x0, y0 = int(np.floor(x)), int(np.floor(y))
        fx, fy = x - x0, y - y0

        def at(i, j):
            return a[min(max(j, 0), h - 1), i % w]

        return (at(x0, y0) * (1 - fx) * (1 - fy) + at(x0 + 1, y0) * fx * (1 - fy) + at(x0, y0 + 1) * (1 - fx) * fy
                + at(x0 + 1, y0 + 1) * fx * fy)

    low = int(np.floor(SKY_DIFFUSE_LOD))
    f = SKY_DIFFUSE_LOD - low
    return (sample(low) * (1 - f) + sample(low + 1) * f) * SKY_DIFFUSE


def look1_light() -> dict:
    """look-1's light as the sheet draws it, in the GLB's frame and linear light. The sun: toward it, its colour, and
    its strength in the shader's terms; `sun_lambert` is what a matte surface facing it returns per unit albedo
    (SUN_STRENGTH / pi). The sky: what a matte surface returns per unit albedo facing straight up, sideways (averaged
    round the horizon) and straight down; between them the sheet's sky is close to a curve in the normal's height,
    sky(y) = horizon + (up - down)/2 * y + ((up + down)/2 - horizon) * y * y."""
    def ring(y):
        r = np.sqrt(max(0.0, 1.0 - y * y))
        dirs = [(r * np.cos(a), y, r * np.sin(a)) for a in np.linspace(0, 2 * np.pi, 72, endpoint=False)]
        return [round(float(c), 4) for c in np.mean([sky_diffuse(d) for d in dirs], axis=0)]

    return {"sun": [float(c) for c in SUN], "sun_colour": list(SUN_COLOUR), "sun_strength": SUN_STRENGTH,
            "sun_lambert": round(SUN_STRENGTH / np.pi, 4),
            "sky": {"up": ring(1.0), "horizon": ring(0.0), "down": ring(-1.0)},
            "tone": TONE, "shadows": "the sun casts shadows (a shadow map)"}
DRAW_LOCK = RLock()


def camera(centre, direction, distance, half_width, perspective=False):
    """A square viewport with WebGPU's zero-to-one clip depth."""
    back = np.array(direction, dtype=float)
    back /= np.linalg.norm(back)
    eye = centre + back * distance
    up = [0, 1, 0] if abs(back[1]) < 0.99 else [0, 0, -np.sign(back[1])]
    right = np.cross(up, back)
    right /= np.linalg.norm(right)
    view = np.eye(4)
    view[:3, :3] = [right, np.cross(back, right), back]
    view[:3, 3] = -view[:3, :3] @ eye
    if perspective:
        near, far = min(0.005, distance / 100), max(distance * 4, 10.0)
        focal = distance / half_width
        proj = np.array(
            [
                [focal, 0, 0, 0],
                [0, focal, 0, 0],
                [0, 0, far / (near - far), near * far / (near - far)],
                [0, 0, -1, 0],
            ]
        )
    else:
        proj = np.diag([1 / half_width, 1 / half_width, -1 / (distance * 2), 1])
    return proj @ view, eye


def sky_picture():
    """Original latitude-longitude studio sky in linear light. Its mip chain broadens rough reflections."""
    y, x = np.mgrid[:64, :128]
    theta = (y + 0.5) / 64 * np.pi
    az = ((x + 0.5) / 128 - 0.5) * 2 * np.pi
    d = np.stack([np.sin(theta) * np.cos(az), np.cos(theta), np.sin(theta) * np.sin(az)], axis=-1)
    up = np.clip(d[:, :, 1, None], 0, 1)
    ground = np.clip(-d[:, :, 1, None], 0, 1)
    radiance = [0.71, 0.72, 0.72] + up * np.array([-0.29, -0.17, 0.02]) - ground * np.array([0.57, 0.58, 0.58])
    softbox = np.clip(d @ np.array([0.75, 0.55, -0.36]), 0, 1) ** 18
    radiance += softbox[:, :, None] * [0.33, 0.32, 0.27]
    return Image.fromarray(np.uint8(np.clip(radiance, 0, 1) * 255)).convert("RGBA")


class Glass(NamedTuple):
    """What a see-through batch needs to be drawn back to front."""

    group: object
    triangles: np.ndarray  # (n, 3) vertex numbers
    centres: np.ndarray  # (n, 3) metres


class Drawn(NamedTuple):
    """One uploaded batch."""

    vertices: object
    indices: object
    count: int
    light: object
    main: object
    glass: Glass | None


def _depths(cam, points):
    """How far each point is from a clip-space camera, in its own depth order."""
    clip = np.concatenate([points, np.ones((len(points), 1))], axis=1) @ np.asarray(cam, dtype=float).T
    return clip[:, 2] / np.maximum(clip[:, 3], 1e-9)


class Renderer:
    _images: dict | None = None

    def __init__(self, adapter):
        info = adapter.info
        self.info = {"name": info["device"], "type": info["adapter_type"], "backend": info["backend_type"]}
        self.device = d = adapter.request_device_sync()
        self.module = d.create_shader_module(code=shader_source())
        self.dark = d.create_buffer_with_data(data=np.zeros(8, dtype=np.float32), usage=wgpu.BufferUsage.UNIFORM)
        # Keep the vertex layout shared by shadows, IDs and the camera. Only
        # normal-mapped primitives need a separate glTF tangent per vertex.
        self.no_tangents = d.create_buffer_with_data(data=np.zeros(4, dtype=np.float32), usage=wgpu.BufferUsage.STORAGE)
        self.uniform = d.create_buffer(size=192, usage=wgpu.BufferUsage.UNIFORM | wgpu.BufferUsage.COPY_DST)
        self.shadow = self.attachment("depth32float", 512, wgpu.TextureUsage.TEXTURE_BINDING)
        self.depth = self.attachment("depth24plus", SIZE, samples=4)
        self.multisample = self.attachment("rgba8unorm-srgb", SIZE, samples=4)
        self.colour = self.attachment("rgba8unorm-srgb", SIZE, wgpu.TextureUsage.COPY_SRC)
        self.environment = self.texture(sky_picture(), "rgba8unorm", mips=6)
        self.white = self.texture(Image.new("RGBA", (1, 1), "white"), "rgba8unorm")
        self.sampler = d.create_sampler(
            address_mode_u="repeat", address_mode_v="repeat", min_filter="linear", mag_filter="linear",
            mipmap_filter="linear",
        )
        self.main = self.pipeline("camera", "depth24plus", [{"format": "rgba8unorm-srgb"}])
        self.light = self.pipeline("light", "depth32float", [])
        # See-through parts: the same shading, mixed over what is drawn already, and hiding nothing drawn later.
        self.glass = self.pipeline("camera", "depth24plus", [{"format": "rgba8unorm-srgb", "blend": {
            "color": {"src_factor": "src-alpha", "dst_factor": "one-minus-src-alpha", "operation": "add"},
            "alpha": {"src_factor": "one", "dst_factor": "one-minus-src-alpha", "operation": "add"},
        }}], depth_write=False)
        resource = {"buffer": self.uniform}
        frame = {
            0: resource,
            1: self.shadow.create_view(),
            2: d.create_sampler(compare="less-equal", min_filter="linear", mag_filter="linear"),
            3: self.environment.create_view(),
            4: d.create_sampler(
                address_mode_u="repeat", min_filter="linear", mag_filter="linear", mipmap_filter="linear"
            ),
        }
        self.main_frame = self.group(self.main, 0, frame)
        self.glass_frame = self.group(self.glass, 0, frame)
        self.light_frame = self.group(self.light, 0, {0: resource})
        self.targets = {}  # (width, height) -> depth, multisample and colour, for pictures of any size

    def attachment(self, fmt, size, extra=0, samples=1):
        width, height = (size, size) if isinstance(size, int) else size
        return self.device.create_texture(
            size=(width, height, 1),
            format=fmt,
            sample_count=samples,
            usage=wgpu.TextureUsage.RENDER_ATTACHMENT | extra,
        )

    def texture(self, image, fmt, mips=1):
        tex = self.device.create_texture(
            size=(*image.size, 1),
            format=fmt,
            mip_level_count=mips,
            usage=wgpu.TextureUsage.TEXTURE_BINDING | wgpu.TextureUsage.COPY_DST,
        )
        for level in range(mips):
            self.device.queue.write_texture(
                {"texture": tex, "mip_level": level},
                image.tobytes(),
                {"bytes_per_row": image.width * 4},
                (*image.size, 1),
            )
            if level + 1 < mips:
                image = smaller(image, fmt == "rgba8unorm-srgb")
        return tex

    def pipeline(self, name, depth_format, targets, *, depth_write=True):
        widths = [3, 3, 2, 4, 4, 4, 2, 4, 2]
        attrs = [
            {"shader_location": i, "offset": sum(widths[:i]) * 4, "format": f"float32x{w}"}
            for i, w in enumerate(widths)
        ]
        return self.device.create_render_pipeline(
            layout="auto",
            vertex={
                "module": self.module,
                "entry_point": name + "_vertex",
                "buffers": [{"array_stride": sum(widths) * 4, "attributes": attrs}],
            },
            primitive={"topology": "triangle-list", "front_face": "ccw"},
            multisample={"count": 4 if targets else 1},
            depth_stencil={"format": depth_format, "depth_write_enabled": depth_write, "depth_compare": "less"},
            fragment={"module": self.module, "entry_point": name + "_fragment", "targets": targets},
        )

    def group(self, pipeline, index, resources):
        return self.device.create_bind_group(
            layout=pipeline.get_bind_group_layout(index),
            entries=[{"binding": k, "resource": v} for k, v in resources.items()],
        )

    def image_view(self, raw, fmt):
        if raw is None:
            return self.white.create_view()
        key = (fmt, raw)
        if self._images is not None and key in self._images:
            return self._images[key]
        with Image.open(BytesIO(raw)) as image:
            # Match the exported glTF sampler (LINEAR_MIPMAP_LINEAR), down to one texel.
            view = self.texture(image.convert("RGBA"), fmt, mips=max(image.size).bit_length()).create_view()
        if self._images is not None:
            self._images[key] = view
        return view

    def upload(self, mesh):
        base = self.image_view(mesh.base_image, "rgba8unorm-srgb")
        packed = self.image_view(mesh.mr_image, "rgba8unorm")

        def buffer(data, usage):
            return self.device.create_buffer_with_data(data=np.ascontiguousarray(data), usage=usage)

        scale = mesh.normal_scale if mesh.normal_image is not None else 0.
        strength = mesh.occlusion_strength if mesh.occlusion_image is not None else 0.
        tangents = self.no_tangents
        if scale and mesh.tangents is not None:
            tangents = buffer(np.asarray(mesh.tangents, dtype=np.float32), wgpu.BufferUsage.STORAGE)
        appearance = self.dark
        if any(mesh.emission) or scale or strength:
            fields = [*mesh.emission, 0, scale, strength, tangents is not self.no_tangents, 0]
            appearance = buffer(np.asarray(fields, dtype=np.float32), wgpu.BufferUsage.UNIFORM)
        look = {0: base, 1: packed, 2: self.sampler, 3: {"buffer": appearance},
                4: self.image_view(mesh.normal_image if scale else None, "rgba8unorm"),
                5: self.image_view(mesh.occlusion_image if strength else None, "rgba8unorm"),
                6: {"buffer": tangents}}
        glass = None
        if mesh.see_through:
            triangles = mesh.indices.reshape(-1, 3)
            glass = Glass(self.group(self.glass, 1, look), triangles, mesh.vertices[triangles, :3].mean(axis=1))
        return Drawn(
            buffer(mesh.vertices, wgpu.BufferUsage.VERTEX),
            buffer(mesh.indices, wgpu.BufferUsage.INDEX),
            len(mesh.indices),
            self.group(self.light, 1, {0: base, 2: self.sampler}),
            self.group(self.main, 1, look),
            glass,
        )

    def paint(self, render, batches, cam, *, shadow_pass=False, solid=False):
        """Draw a pass's batches: the solid ones, then the see-through ones from the farthest triangle to the
        nearest. A see-through part casts no shadow. `solid` draws every part as solid, for a value's colours."""
        clear = [] if solid else [b for b in batches if b.glass is not None]
        render.set_pipeline(self.light if shadow_pass else self.main)
        render.set_bind_group(0, self.light_frame if shadow_pass else self.main_frame)
        for b in batches:
            if b.glass is not None and not solid:
                continue
            render.set_bind_group(1, b.light if shadow_pass else b.main)
            render.set_vertex_buffer(0, b.vertices)
            render.set_index_buffer(b.indices, "uint32")
            render.draw_indexed(b.count)
        if shadow_pass or not clear:
            return
        render.set_pipeline(self.glass)
        render.set_bind_group(0, self.glass_frame)
        # One order for every batch's triangles. Each run of one batch's is drawn in one call.
        depths = [-_depths(cam, b.glass.centres) for b in clear]
        owner = np.repeat(np.arange(len(clear)), [len(d) for d in depths])
        turns = owner[np.argsort(np.concatenate(depths), kind="stable")]
        starts = np.flatnonzero(np.concatenate([[True], turns[1:] != turns[:-1]]))
        sorted_indices = [self.device.create_buffer_with_data(
            data=np.ascontiguousarray(b.glass.triangles[np.argsort(d, kind="stable")], dtype=np.uint32),
            usage=wgpu.BufferUsage.INDEX) for b, d in zip(clear, depths)]
        drawn = [0] * len(clear)
        for start, end in zip(starts, [*starts[1:], len(turns)]):
            k, count = int(turns[start]), int(end - start) * 3
            render.set_bind_group(1, clear[k].glass.group)
            render.set_vertex_buffer(0, clear[k].vertices)
            render.set_index_buffer(sorted_indices[k], "uint32")
            render.draw_indexed(count, 1, drawn[k])
            drawn[k] += count

    def tile(
        self,
        batches,
        centre,
        radius,
        direction,
        *,
        distance=None,
        width_m=None,
        wind=(0.0, 1.0, 0.0, 0.0),
        value=(-1.0, 0.0, 1.0),
        shadows=True,
        clear=None,
    ):
        """Fit close views or take a native-pixel crop of the canonical 1080-line distance camera."""
        from greenware.matrix.compare import VIEW

        focal = VIEW["lines"] / (2 * np.tan(np.radians(VIEW["fov_deg"] / 2)))
        far = distance is not None
        eye_distance = distance if far else radius * 4.0
        half = SIZE * eye_distance / (2 * focal) if far else (width_m / 2 if width_m else radius)
        cam, eye = camera(centre, direction, eye_distance, half, far)
        light, _ = camera(centre, SUN, radius * 4.0, radius * 1.5)
        data = np.r_[cam.T.ravel(), light.T.ravel(), eye, 1.0, SUN, 0.0, wind, value, 2.0 if shadows else 0.0].astype("f4")
        self.device.queue.write_buffer(self.uniform, 0, data)
        enc = self.device.create_command_encoder()
        for shadow_pass in (True, False):
            colours = (
                []
                if shadow_pass
                else [
                    {
                        "view": self.multisample.create_view(),
                        "resolve_target": self.colour.create_view(),
                        "clear_value": clear or (0.29, 0.315, 0.34, 1.0),
                        "load_op": "clear",
                        "store_op": "store",
                    }
                ]
            )
            depth = self.shadow if shadow_pass else self.depth
            render = enc.begin_render_pass(
                color_attachments=colours,
                depth_stencil_attachment={
                    "view": depth.create_view(),
                    "depth_clear_value": 1.0,
                    "depth_load_op": "clear",
                    "depth_store_op": "store",
                },
            )
            self.paint(render, batches, cam, shadow_pass=shadow_pass, solid=value[0] >= 0)
            render.end()
        self.device.queue.submit([enc.finish()])
        raw = self.device.queue.read_texture(
            {"texture": self.colour}, {"bytes_per_row": SIZE * 4}, (SIZE, SIZE, 1)
        )
        return Image.frombytes("RGBA", (SIZE, SIZE), bytes(raw)).convert("RGB")

    def sized(self, size):
        """The depth, multisample and colour targets for one picture size. The last few sizes are kept."""
        if size not in self.targets:
            while len(self.targets) >= 4:
                for texture in self.targets.pop(next(iter(self.targets))):
                    texture.destroy()
            self.targets[size] = (
                self.attachment("depth24plus", size, samples=4),
                self.attachment("rgba8unorm-srgb", size, samples=4),
                self.attachment("rgba8unorm-srgb", size, wgpu.TextureUsage.COPY_SRC),
            )
        return self.targets[size]

    def view(self, batches, cam, eye, light, size, *, shadows=True, casters=None, clear=None):
        """One picture of any width and height from a camera matrix. `light` is the sun's shadow camera, which the
        caller fits to the whole asset, so a close view keeps the shadows that fall into it. Given `clear` (an RGBA
        background), the picture keeps its alpha: where nothing is drawn it is the background's (M2-08)."""
        width, height = size
        depth, multisample, colour = self.sized((width, height))
        shadow_mode = float(shadows) * (2 if casters is not None else 1)
        data = np.r_[
            cam.T.ravel(), light.T.ravel(), eye, 1.0, SUN, 0.0, (0.0, 1.0, 0.0, 0.0), (-1.0, 0.0, 1.0), shadow_mode
        ].astype("f4")
        self.device.queue.write_buffer(self.uniform, 0, data)
        enc = self.device.create_command_encoder()
        for shadow_pass in (True, False):
            colours = (
                []
                if shadow_pass
                else [
                    {
                        "view": multisample.create_view(),
                        "resolve_target": colour.create_view(),
                        "clear_value": clear or (0.29, 0.315, 0.34, 1.0),
                        "load_op": "clear",
                        "store_op": "store",
                    }
                ]
            )
            render = enc.begin_render_pass(
                color_attachments=colours,
                depth_stencil_attachment={
                    "view": (self.shadow if shadow_pass else depth).create_view(),
                    "depth_clear_value": 1.0,
                    "depth_load_op": "clear",
                    "depth_store_op": "store",
                },
            )
            # The synthetic ground receives shadows. Rendering it into the map also
            # makes it shadow itself on shallow depth slopes.
            visible = casters if shadow_pass and casters is not None else batches
            self.paint(render, visible, cam, shadow_pass=shadow_pass)
            render.end()
        self.device.queue.submit([enc.finish()])
        raw = self.device.queue.read_texture({"texture": colour}, {"bytes_per_row": width * 4}, (width, height, 1))
        picture = Image.frombytes("RGBA", (width, height), bytes(raw))
        return picture if clear is not None else picture.convert("RGB")

    def ids(self, batches, cam, size):
        """Which part each pixel shows, from a camera matrix: every batch drawn solid, unlit, its vertices' colour
        holding the part's number plus one in red and green (0 where nothing is drawn). No edge is blended, so
        each pixel holds one part's number exactly (M2-08)."""
        width, height = size
        if getattr(self, "_ids", None) is None:
            module = self.device.create_shader_module(code=Path(__file__).with_name("ids.wgsl").read_text("utf-8"))
            widths = [3, 3, 2, 4, 4, 4, 2, 4, 2]
            attrs = [{"shader_location": i, "offset": sum(widths[:i]) * 4, "format": f"float32x{w}"}
                     for i, w in enumerate(widths)]
            self._ids = self.device.create_render_pipeline(
                layout="auto",
                vertex={"module": module, "entry_point": "ids_vertex",
                        "buffers": [{"array_stride": sum(widths) * 4, "attributes": attrs}]},
                primitive={"topology": "triangle-list", "front_face": "ccw"},
                depth_stencil={"format": "depth24plus", "depth_write_enabled": True, "depth_compare": "less"},
                fragment={"module": module, "entry_point": "ids_fragment", "targets": [{"format": "rgba8unorm"}]},
            )
            self._ids_uniform = self.device.create_buffer(
                size=64, usage=wgpu.BufferUsage.UNIFORM | wgpu.BufferUsage.COPY_DST)
            self._ids_frame = self.group(self._ids, 0, {0: {"buffer": self._ids_uniform}})
        depth = self.attachment("depth24plus", (width, height))
        colour = self.attachment("rgba8unorm", (width, height), wgpu.TextureUsage.COPY_SRC)
        self.device.queue.write_buffer(self._ids_uniform, 0, np.asarray(cam, dtype="f4").T.ravel().tobytes())
        enc = self.device.create_command_encoder()
        render = enc.begin_render_pass(
            color_attachments=[{"view": colour.create_view(), "clear_value": (0, 0, 0, 0), "load_op": "clear",
                                "store_op": "store"}],
            depth_stencil_attachment={"view": depth.create_view(), "depth_clear_value": 1.0,
                                      "depth_load_op": "clear", "depth_store_op": "store"},
        )
        render.set_pipeline(self._ids)
        render.set_bind_group(0, self._ids_frame)
        for b in batches:
            render.set_vertex_buffer(0, b.vertices)
            render.set_index_buffer(b.indices, "uint32")
            render.draw_indexed(b.count)
        render.end()
        self.device.queue.submit([enc.finish()])
        raw = self.device.queue.read_texture({"texture": colour}, {"bytes_per_row": width * 4}, (width, height, 1))
        pixels = np.frombuffer(bytes(raw), dtype=np.uint8).reshape(height, width, 4).astype(np.int64)
        depth.destroy()
        colour.destroy()
        return pixels[..., 0] + 256 * pixels[..., 1] - 1


_renderers = {}


def _raise_if_lost(exc):
    detail = str(exc).lower()
    if any(text in detail for text in ("device lost", "lost device", "device was lost", "device is lost",
                                        "devicelost", "device has been lost", "device is invalid")):
        raise DeviceLost("VIEW_FAILED", "WebGPU lost the rendering device",
                         "check the graphics driver and retry the draw") from exc


@contextmanager
def drawing(device):
    with DRAW_LOCK:
        try:
            gpu = renderer(device)
            # The renderer survives a request. A placement's art should only
            # stay on the device for this draw, shared across copies and poses.
            prior = gpu._images
            gpu._images = {}
            try:
                yield gpu
            finally:
                gpu._images = prior
        except (RuntimeError, wgpu.GPUError) as exc:
            _renderers.pop(device, None)
            _raise_if_lost(exc)
            if not isinstance(exc, wgpu.GPUError):
                raise
            raise GreenwareError(
                "VIEW_FAILED",
                "WebGPU could not finish the review sheets",
                "check the graphics driver and retry the draw",
            ) from exc


def _candidates(device):
    rank = {"DiscreteGPU": 0, "IntegratedGPU": 1, "VirtualGPU": 2, "CPU": 3}
    if device in ("auto", "cpu"):
        # Opening all graphics backends just to pick one can fault in a Windows driver
        # while it releases an unused adapter. Ask WebGPU for the preferred device first.
        try:
            preferred = wgpu.gpu.request_adapter_sync(
                power_preference="high-performance", force_fallback_adapter=device == "cpu"
            )
        except (RuntimeError, wgpu.GPUError) as exc:
            _raise_if_lost(exc)
            preferred = None
        if preferred is not None:
            yield preferred, ()
    try:
        adapters = sorted(wgpu.gpu.enumerate_adapters_sync(), key=lambda a: rank.get(a.info["adapter_type"], 4))
    except (RuntimeError, wgpu.GPUError) as exc:
        _raise_if_lost(exc)
        raise GreenwareError(
            "DEVICE_UNAVAILABLE", "WebGPU could not enumerate devices", "check the graphics driver"
        ) from exc
    for adapter in adapters:
        yield adapter, adapters


def renderer(device):
    if device not in ("auto", "gpu", "cpu"):
        raise GreenwareError("BAD_ARGUMENT", f"unknown device {device!r}", "choose auto, gpu or cpu")
    if device in _renderers:
        return _renderers[device]
    hardware = {"DiscreteGPU", "IntegratedGPU", "VirtualGPU"}
    allowed = {"cpu": {"CPU"}, "gpu": hardware, "auto": hardware | {"CPU"}}[device]
    for adapter, inventory in _candidates(device):
        if adapter.info["adapter_type"] not in allowed:
            continue
        try:
            result = Renderer(adapter)
        except wgpu.GPUValidationError:
            raise
        except (RuntimeError, wgpu.GPUError) as exc:
            _raise_if_lost(exc)
            continue
        # Keep enumerated handles alive through this device’s submissions.
        if device == "auto" and adapter.info["adapter_type"] == "CPU":
            result.info["selection_reason"] = "WebGPU selected its software adapter for this auto draw"
        result._adapters = inventory
        _renderers[device] = result
        return result
    raise GreenwareError(
        "DEVICE_UNAVAILABLE", f"no working WebGPU {device} device", "check the driver or choose another device"
    )
