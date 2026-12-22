"""Write the Dove Wash textures as WebP for pack-wash.mjs. Run from site/: python scripts/wash_textures.py .local/wash"""
import hashlib
import io
import json
import struct
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
media = json.loads(Path("public/library/workshops.json").read_text(encoding="utf-8"))["media"]
before = after = 0
for key in ("local:dove/dove", "runoff"):
    data = b"".join(Path("public" + url).read_bytes() for url in media[key]["model"])
    size = struct.unpack_from("<I", data, 12)[0]
    doc, body = json.loads(data[20:20 + size]), data[28 + size:]
    normals = {doc["textures"][m["normalTexture"]["index"]]["source"] for m in doc["materials"] if "normalTexture" in m}
    def convert(item, doc=doc, body=body, normals=normals):
        i, image = item
        view = doc["bufferViews"][image["bufferView"]]
        start = view.get("byteOffset", 0)
        png = body[start:start + view["byteLength"]]
        path = out / (hashlib.sha256(png).hexdigest()[:20] + ".webp")
        if not path.exists():
            picture = Image.open(io.BytesIO(png)).convert("RGB")
            if i in normals:
                # Lossy WebP turns normals by 12 degrees. Steps of 4 in 255 stay lossless and turn them by .7.
                exact = np.asarray(picture, float)
                stepped = np.clip(np.round(exact / 4) * 4, 0, 255).astype("uint8")
                Image.fromarray(stepped).save(path, "WEBP", lossless=True, quality=100, method=6)
                p, q = (v / 127.5 - 1 for v in (exact, stepped.astype(float)))
                cos = (p * q).sum(-1) / np.linalg.norm(p, axis=-1) / np.linalg.norm(q, axis=-1)
                error = np.degrees(np.arccos(np.clip(cos, -1, 1))).mean()
                assert error < 1, f"{path.name}: normals turn {error:.1f} degrees"
            else:
                picture.save(path, "WEBP", quality=88, method=6)
        return len(png), path.stat().st_size

    with ThreadPoolExecutor(4) as pool:
        for png, webp in pool.map(convert, enumerate(doc["images"])):
            before, after = before + png, after + webp
print(f"{before / 1e6:.1f} MB of PNG, {after / 1e6:.1f} MB of WebP")
