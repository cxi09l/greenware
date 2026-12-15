"""Scene: what a scene program builds and returns. It names assets by their programs and places them; it runs none of
those programs and draws nothing."""
from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from greenware.author.asset import FLOAT32_MAX, _is_number, _name, _plain
from greenware.author.targets import scene_target_spec


@dataclass(frozen=True)
class AssetRef:
    """A handle to an asset a scene has named, for place(). It belongs to the scene that made it: another scene
    refuses it, even one of the same name."""

    index: int
    program: str
    scene: str = ""  # the name of the scene that made it, for messages
    _owner: object = field(default=None, repr=False)  # that scene's own token: twin scenes' handles differ


def _three(label: str, value: Any) -> list[float]:
    """Three numbers a 32-bit float holds, which is what a GLB stores: this refuses NaN and infinity too."""
    value = _plain(value)
    if (not isinstance(value, list) or len(value) != 3
            or not all(_is_number(x) and abs(x) <= FLOAT32_MAX for x in value)):
        raise ValueError(f"{label} must be three finite numbers, such as (1.5, 0, 0), not {value!r}")
    return [float(x) for x in value]


def _json(label: str, value: Any) -> Any:
    """A value as the plain data a program's PARAMS can hold."""
    from greenware.record.plain import plain_fault

    try:
        plain = json.loads(json.dumps(value, default=lambda v: v.tolist(), allow_nan=False))
    except (AttributeError, RecursionError, TypeError, ValueError):
        raise ValueError(f"{label} must be text, a finite number, True or False, None, or a list or dict of those, "
                         f"nested no more than 64 deep, not {_shown(value)}") from None
    if fault := plain_fault(plain, finite=True):
        raise ValueError(f"{label} {fault}")
    return plain


def _shown(value: Any) -> str:
    try:
        text = repr(value)
    except RecursionError:
        return "what was given"
    return text if len(text) <= 80 else text[:77] + "..."


class Scene:
    """A scene as placed assets. A scene program's `build(p)` returns one of these."""

    def __init__(self, name: str) -> None:
        """What a scene program's build(p) returns."""
        self.name = _name("scene", name)
        self._assets: list[str] = []
        self._placements: list[dict[str, Any]] = []
        self._shared: dict[str, Any] = {}
        self._targets: dict | None = None
        self._environment: dict | None = None
        self._keys: set[str] = set()
        self._token = object()  # a handle's mark that this scene made it

    def shared(self, **values: Any) -> None:
        """Set values in every asset's PARAMS. One palette and one module size, say, so the assets agree. A
        placement's own params win over them."""
        twice = sorted(values.keys() & self._shared.keys())
        if twice:
            raise ValueError(f"shared values already given: {', '.join(twice)}")
        self._shared.update({name: _json(f"shared value {name}", value) for name, value in values.items()})

    def asset(self, program: str) -> AssetRef:
        """Name an asset by its program's path, from this file's folder."""
        from greenware.record.scene import asset_program_fault

        fault = asset_program_fault(program)
        if fault:
            raise ValueError(fault)
        if program not in self._assets:
            self._assets.append(program)
        return AssetRef(self._assets.index(program), program, self.name, self._token)

    def place(self, handle: AssetRef, *, at: Any = (0, 0, 0), turn: Any = 0, params: dict | None = None,
              key: str | None = None) -> None:
        """Place an asset, with a turn and PARAMS of its own. `at` is in metres. `turn` is degrees about +Z, or
        (x, y, z) degrees as a part's turn is. The same program with other params is another asset.
        A unique key keeps the node's name stable when other placements are added or removed."""
        if key is not None:
            key = _name("placement key", key)
            if key.casefold() in self._keys:
                raise ValueError(f"placement key {key!r} is already used in this scene")
        if isinstance(handle, AssetRef) and handle._owner is not self._token and handle._owner is not None:
            raise ValueError(f"place() takes an asset of {self.name!r}: {handle.program} was named by another scene "
                             f"{handle.scene!r}, and an asset's handle works only in the scene that made it")
        if (not isinstance(handle, AssetRef) or handle._owner is None or not isinstance(handle.index, int)
                or not 0 <= handle.index < len(self._assets) or self._assets[handle.index] != handle.program):
            raise ValueError("place() takes what this scene's asset() gave, such as "
                             "lamp = scene.asset('street_lamp.gw.py')")
        if params is not None and not isinstance(params, Mapping):
            raise ValueError(f"params is a dict of the asset's PARAMS, such as {{'height': 3}}, not {params!r}")
        turn = _plain(turn)
        self._placements.append({
            "asset": handle.index,
            **({"key": key} if key is not None else {}),
            "at": _three("at", at),
            "turn": _three("turn", [0, 0, turn] if _is_number(turn) else turn),
            "params": {str(name): _json(f"parameter {name}", value) for name, value in (params or {}).items()},
        })
        if key is not None:
            self._keys.add(key.casefold())

    def environment(self, *, sky=(.55, .72, .93), sun=(-1., -1., 2.), sun_color=(1., .93, .81),
                    sun_strength=1., fog=None, fog_distance=None) -> None:
        """Suggest sky, sun and optional mist. Linear RGB, direction toward the sun, distance in metres."""
        from greenware.record.scene import Environment

        if self._environment is not None:
            raise ValueError("give the scene its environment only once")
        toward = _three("sun", sun)
        length = math.hypot(*toward)
        if length == 0:
            raise ValueError("sun needs a direction such as (1, -1, 2)")
        if fog is None and fog_distance is not None:
            fog = sky
        settings = Environment(sky=_three("sky", sky), sun=tuple(c / length for c in toward),
                               sun_color=_three("sun_color", sun_color), sun_strength=sun_strength,
                               fog=_three("fog", fog) if fog is not None else None, fog_distance=fog_distance)
        self._environment = settings.model_dump(mode="json", exclude_none=True)

    def targets(self, *, draw_calls: int | None = None, triangles: int | None = None,
                warn: str | list[str] = ()) -> None:
        """The most the whole scene may draw: a miss fails the build, or only warns for the targets `warn` names."""
        added = scene_target_spec(draw_calls=draw_calls, triangles=triangles, warn=warn)
        warned = added.pop("warn", [])
        held = dict(self._targets or {})
        twice = sorted(added.keys() & held.keys() - {"warn"})
        if twice:
            raise ValueError(f"targets already given: {', '.join(twice)}")
        warned = list(dict.fromkeys([*held.pop("warn", []), *warned]))
        self._targets = {**held, **added, **({"warn": warned} if warned else {})}

    def to_record(self, *, params: dict[str, Any]) -> dict[str, Any]:
        """What the program asks for, as plain data: checked as record.scene.ScenePlan."""
        plan = {"greenware": "scene-plan-1", "scene": self.name, "params": params, "shared": dict(self._shared),
                "assets": list(self._assets), "placements": [dict(p) for p in self._placements]}
        if self._targets is not None:
            plan["targets"] = dict(self._targets)
        if self._environment is not None:
            plan["environment"] = _json("environment", self._environment)
        return plan
