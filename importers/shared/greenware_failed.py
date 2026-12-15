"""A build that missed its targets, shared by the Python importers (MS-14).

Such a build writes what it drew to out/<asset>.failed/ to be looked at, and its sidecar holds `failed`: the targets
it missed. It is never a bundle to import, wherever the folder is copied or whatever it is named."""
from __future__ import annotations


def check_values(sidecar):
    """Reject a value layout that aliases a channel or needs more sets than this importer supports."""
    fields = sidecar.get("values", {})
    if not isinstance(fields, dict):
        raise ValueError("BAD_BUNDLE: values must be a dictionary. Rebuild from the original program.")
    sliding = any(b.get("name") == "level_slide" for b in sidecar.get("behaviours", ()) if isinstance(b, dict))
    used = set()
    for name, row in fields.items():
        slot = row.get("set") if isinstance(row, dict) else None
        channel = row.get("channel") if isinstance(row, dict) else None
        if (type(slot) is not int or not 1 <= slot <= (4 if sliding else 3) or channel not in ("x", "y")
                or (slot, channel) in used):
            raise ValueError(f"BAD_BUNDLE: no usable value channel for {name}. Rebuild from the original program.")
        used.add((slot, channel))


def refuse_failed(sidecar: dict) -> None:
    """Raise ValueError when the sidecar is a failed build's, naming the targets it missed."""
    if "failed" not in sidecar:
        return
    rows = sidecar["failed"]
    said = [r["message"] for r in (rows if isinstance(rows, list) else [])
            if isinstance(r, dict) and all(isinstance(r.get(k), str) and r[k] for k in ("target", "message"))]
    if not isinstance(rows, list) or not rows or len(said) != len(rows):
        raise ValueError("BAD_BUNDLE: the sidecar says the build failed, but does not list the targets it missed "
                         "as a failed build writes them: the bundle is damaged")
    raise ValueError(f"FAILED_BUNDLE: {sidecar.get('asset', 'this bundle')} is what a build drew when it missed its "
                     f"targets: {'; '.join(said)}. It is only for looking at, with picture or measure: a bundle to "
                     "import comes from a build that meets its targets")
