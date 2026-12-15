"""Render Aurelian from the local Greenware GLB using a deterministic camera rail.

Use the exclusive drawing queue. Previews are silent MP4s. Masters and scouts
produce zero-based PNGs, with settings and exact camera tracks alongside.
"""
import argparse
import base64
import json
import os
import shutil
import subprocess
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from common import COUNT, RATE, ROOT, SITE, SOURCE, digest, encode_settings, take_path, verify_clip

THREE = SITE / "node_modules" / "three"
ORBIT = SITE / "src" / "worlds" / "orbit.ts"
HTML = b"""<!doctype html><meta charset="utf-8"><title>Aurelian</title><link rel="icon" href="data:,">
<script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script>
<script type="module" src="/camera.js"></script>"""


def vessel(override):
    if override:
        model = (ROOT / override).resolve()
    else:
        manifest = SITE / "src" / "data" / "aurelian.model.json"
        info = json.loads(manifest.read_text("utf-8"))
        model = (SITE / "public" / "models" / info["file"]).resolve()
    if not any(model.is_relative_to(p.resolve()) for p in (ROOT / "out", SITE / "public" / "models")):
        raise ValueError("Use a model in out or site/public/models.")
    if model.suffix.lower() != ".glb" or not model.is_file():
        raise FileNotFoundError(model)
    if not override and model.stat().st_size != info["bytes"]:
        raise ValueError("Staged model differs from the site manifest.")
    return model


def chrome():
    if program := os.getenv("GREENWARE_CHROME"):
        return program
    if program := shutil.which("google-chrome") or shutil.which("chrome"):
        return program
    if install := os.getenv("PROGRAMFILES"):
        path = Path(install) / "Google" / "Chrome" / "Application" / "chrome.exe"
        if path.is_file():
            return str(path)
    raise FileNotFoundError("Set GREENWARE_CHROME to an installed Chrome executable.")


def sky():
    """Use the site's TypeScript source without a second copy or a bundler."""
    script = """
      import {stripTypeScriptTypes} from 'node:module'
      import {readFileSync} from 'node:fs'
      process.stdout.write(stripTypeScriptTypes(readFileSync(0, 'utf8'), {mode:'transform'}))
    """
    return subprocess.check_output(["node", "--input-type=module", "-e", script], input=ORBIT.read_bytes())


class Handler(BaseHTTPRequestHandler):
    """Expose the selected model, camera and Three.js modules on loopback only."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        route = urlsplit(self.path).path
        if route in self.server.files:
            content_type, data = self.server.files[route]
        elif route.startswith("/three/") and route.endswith(".js"):
            file = (THREE / route.removeprefix("/three/")).resolve()
            if not file.is_relative_to(THREE.resolve()) or not file.is_file():
                self.send_error(404)
                return
            content_type, data = "application/javascript", file.read_bytes()
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


@contextmanager
def studio(model, options):
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server, sync_playwright() as pw:
        server.files = {
            "/": ("text/html", HTML),
            "/camera.js": ("application/javascript", (SOURCE / "camera.js").read_bytes()),
            "/sky.js": ("application/javascript", sky()),
            "/ship": ("model/gltf-binary", model.read_bytes()),
        }
        host = f"http://127.0.0.1:{server.server_port}/"
        browser = pw.chromium.launch(executable_path=chrome(), headless=True, args=[
            "--no-first-run", "--enable-webgl", "--ignore-gpu-blocklist",
            "--disable-background-networking", "--disable-extensions", "--force-color-profile=srgb",
        ])
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            page = browser.new_page(viewport={"width": options["w"], "height": options["h"]})
            errors = []
            page.route("**/*", lambda route: route.continue_()
                       if route.request.url.startswith((host, "blob:", "data:")) else route.abort())
            page.on("pageerror", lambda event: errors.append(str(event)))
            page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
            page.add_init_script("""window.addEventListener('error',e=>window.failed=e.message)
                window.addEventListener('unhandledrejection',e=>window.failed=String(e.reason))""")
            page.goto(host)
            page.wait_for_function("window.ready || window.failed", timeout=60000)
            if errors or page.evaluate("window.failed"):
                raise RuntimeError(errors or page.evaluate("window.failed"))
            print(page.evaluate("o=>window.start(o)", options), flush=True)
            yield page, errors
        finally:
            browser.close()
            server.shutdown()


def preview(path):
    command = [
        "ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "image2pipe", "-framerate", str(RATE),
        "-vcodec", "mjpeg", "-i", "pipe:0", *encode_settings(False), str(path),
    ]
    return subprocess.Popen(command, stdin=subprocess.PIPE)


def render(args):
    model = vessel(args.ship)
    folder = take_path(args.take)
    folder.mkdir(parents=True, exist_ok=True)
    lossless = args.master or bool(args.scout)
    width, height = (1920, 1080) if args.master else (960, 540)
    if args.portrait:
        width, height = height, width
    frames = sorted(set(args.scout)) if args.scout else range(args.first, args.stop)
    settings = {
        "w": width, "h": height, "rate": RATE, "frames": COUNT, "lossless": lossless,
        "ss": args.ss or (1.75 if args.master else 1.38),
        "samples": args.shutter or (4 if args.master else 2),
        "beats": {"charge": 287, "departure": 298},
    }
    sources = [SOURCE / name for name in ("camera.js", "render.py", "common.py")]
    sources.extend([THREE / "package.json", ORBIT, model])
    record = {**settings, "sha256": {path.name: digest(path) for path in sources}}
    manifest = folder / "sources.json"
    if manifest.exists():
        if json.loads(manifest.read_text("utf-8")) != record:
            raise ValueError("Inputs changed. Use a fresh take name.")
    else:
        manifest.write_text(json.dumps(record, indent=2), "utf-8")

    movie = folder / "preview.tmp.mp4"
    with studio(model, settings) as (page, errors):
        encoder = None if lossless else preview(movie)
        try:
            for frame in frames:
                data = base64.b64decode(page.evaluate("n=>window.record(n)", frame))
                if errors:
                    raise RuntimeError(errors)
                if encoder:
                    encoder.stdin.write(data)
                else:
                    target = folder / f"{frame:04d}.png"
                    temp = target.with_suffix(".tmp")
                    temp.write_bytes(data)
                    temp.replace(target)
                if frame % 48 == 0:
                    print("Frame", frame, flush=True)
            track = page.evaluate("window.check()")
            if errors:
                raise RuntimeError(errors)
            if [entry["frame"] for entry in track] != list(frames):
                raise ValueError("Incomplete camera track.")
            path = folder / f"track-{frames[0]:04d}-{frames[-1]:04d}.json"
            path.write_text(json.dumps(track, separators=(",", ":")), "utf-8")
        finally:
            if encoder:
                encoder.stdin.close()
                if encoder.wait() != 0:
                    raise RuntimeError("FFmpeg could not write the preview.")
    if not lossless:
        print(verify_clip(movie, width, height, len(frames)))
        movie.replace(folder / "aurelian.mp4")
    print(f"{len(frames)} views in {folder}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("take", help="Local output name under site/.local/films/aurelian")
    parser.add_argument("--ship", help="Alternate GLB relative to the checkout root")
    parser.add_argument("--master", action="store_true", help="Write numbered HD frames")
    parser.add_argument("--portrait", action="store_true", help="Use the separate vertical rail")
    parser.add_argument("--scout", nargs="+", type=int, help="Write individual PNGs at these frames")
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--stop", type=int, default=COUNT, help="Exclusive frame limit")
    parser.add_argument("--ss", type=float, help="Spatial supersampling factor")
    parser.add_argument("--shutter", type=int, help="Time samples per frame")
    args = parser.parse_args()
    if not 0 <= args.first < args.stop <= COUNT:
        parser.error("Frame range must fit the shot.")
    if args.scout and any(not 0 <= n < COUNT for n in args.scout):
        parser.error("Scout frame outside the shot.")
    if not args.master and not args.scout and (args.first != 0 or args.stop != COUNT):
        parser.error("Use --master for frame ranges or --scout for individual images.")
    if args.ss is not None and not 1 <= args.ss <= 2:
        parser.error("Choose a supersampling factor between 1 and 2.")
    if args.shutter is not None and not 1 <= args.shutter <= 12:
        parser.error("Choose 1–12 shutter samples.")
    render(args)


if __name__ == "__main__":
    main()

