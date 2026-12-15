"""Compare an asset's swap slots as an engine holds them with the bundle (M1-51, a proposal).

A receipt for an asset with swap slots carries, under `skin`, `slots`: for each slot as the engine imported it,
- `name`: the slot's name, as the sidecar gives it (the engine's own object may carry a suffix of its own);
- `skeleton`: what deforms it, by the engine's own name or id: the same for every slot, and the body's (the
  skin's `skeleton`, where the receipt gives one);
- `joints`: the bones its vertices are bound to, by name, in the order the engine binds them;
- `triangles`: its triangles;
- `hides` and `shows`: whether hiding it, on the placed asset, hides it and nothing else, and showing it again
  brings back what was shown.

Each slot's vertices are among the skin's own, at rest and through the test clip (matrix/skin.py), so they are
not compared again here.
"""
from __future__ import annotations

from greenware.bundle.read import Bundle


def compare_slots(engine: str, receipt: dict, bundle: Bundle) -> tuple[list[str], dict]:
    """(mismatches, checks) for the swap slots; nothing for an asset with none."""
    want = bundle.sidecar.get("slots") or []
    skin = receipt.get("skin") if isinstance(receipt.get("skin"), dict) else {}
    got = skin.get("slots")
    if not want:
        return (["slots: the engine reports swap slots, the bundle has none"] if got else []), {}
    if not isinstance(got, list) or not all(isinstance(s, dict) for s in got):
        return ["slots: missing from the receipt's skin"], {}
    out: list[str] = []
    by_name = {s.get("name"): s for s in got}
    names = [s["name"] for s in want]
    if sorted(map(str, by_name)) != sorted(names) or len(by_name) != len(got):
        out.append(f"slots: {[s.get('name') for s in got]}, expected {names}")
    bones = [b.name for b in bundle.skin.bones] if bundle.skin is not None else []
    skeletons = {repr(s.get("skeleton")) for s in got}
    if "skeleton" in skin:
        skeletons.add(repr(skin["skeleton"]))
    if len(skeletons) != 1 or any(s.get("skeleton") in (None, "", []) for s in got):
        out.append(f"slots: deformed by {sorted(skeletons)}, expected one skeleton for the body and every slot")
    for s in want:
        g = by_name.get(s["name"])
        if g is None:
            continue
        joints = g.get("joints")
        if not isinstance(joints, list) or sorted(map(str, joints)) != sorted(bones):
            out.append(f"slot {s['name']}: bound to {joints!r}, expected the skin's bones {bones}")
        if g.get("triangles") != s["triangles"]:
            out.append(f"slot {s['name']}: {g.get('triangles')!r} triangles, expected {s['triangles']}")
        for key in ("hides", "shows"):
            if g.get(key) is not True:
                out.append(f"slot {s['name']}: {key} is {g.get(key)!r}: hiding the slot must hide it alone, and "
                           "showing it bring it back")
    checks = {"slots": names, "joint_orders": {s.get("name"): s.get("joints") == bones for s in got},
              "skeletons": len(skeletons)}
    return out, checks
