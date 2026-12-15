"""Serve two Pipit runtime deliveries on loopback. Stop with Ctrl+C."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import webbrowser

from greenware.engine_resources import packaged_root
from greenware.matrix.three import serve


def _copy_model(source: Path, dest: Path):
    # Serve only the sidecar and three binary files pinned by this delivery.
    # A workspace or parent folder must never become a web root.
    names = {"pipit.gw.json", "pipit.glb", "pipit.1.glb", "pipit.2.glb"}
    index = "pipit.files.json"
    manifest = (source / index).read_bytes()
    pins = json.loads(manifest)["files"]
    if set(pins) != names:
        raise ValueError(f"Export a three-level Pipit runtime bundle in {source}.")
    dest.mkdir()
    for name in names:
        raw = (source / name).read_bytes()
        if sha256(raw).hexdigest() != pins[name]:
            raise ValueError(f"{source / name} changed. Export again before previewing.")
        if name == "pipit.gw.json" and json.loads(raw).get("runtime") != "runtime-1":
            raise ValueError(f"Use a runtime export for {source}.")
        (dest / name).write_bytes(raw)
    (dest / index).write_bytes(manifest)


@contextmanager
def preview(first: Path, revised: Path):
    res = packaged_root()
    with TemporaryDirectory(prefix="pipit-") as temp:
        site = Path(temp)
        _copy_model(first, site / "first")
        _copy_model(revised, site / "revised")
        for name in ("index.html", "viewer.js", "viewer.css"):
            (site / name).write_bytes(Path(__file__).with_name(name).read_bytes())
        server, port = serve({
            "/truck/": site,
            "/reader/": res / "importers/greenware-three",
            "/three/": res / "node_modules/three",
        })
        try:
            yield f"http://127.0.0.1:{port}/truck/index.html"
        finally:
            server.shutdown()
            server.server_close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path, help="First exported runtime folder")
    parser.add_argument("revised", type=Path, help="Revised runtime folder")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    try:
        with preview(args.first, args.revised) as url:
            print(f"Open {url}  (press Ctrl+C here to stop)", flush=True)
            if not args.no_browser:
                webbrowser.open(url)
            Event().wait()
    except (OSError, ValueError, KeyError) as exc:
        parser.error(f"{exc} Check both runtime exports and try again.")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
