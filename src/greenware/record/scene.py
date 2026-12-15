"""The scene record's schema. What a scene program asks for (ScenePlan) is checked before any of its assets' programs
runs; the finished record (SceneRecord), with each asset's source id, before anything is drawn."""
from __future__ import annotations

import math
from pathlib import PurePosixPath, PureWindowsPath
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from greenware.author.asset import FLOAT32_MAX
from greenware.record.limits import LIMITS
from greenware.record.plain import plain_fault
from greenware.record.schema import _SHA256_RE, Frame, NamePattern

# A GLB's places and turns are stored as 32-bit floats.
Number = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=-FLOAT32_MAX, le=FLOAT32_MAX)]
Three = tuple[Number, Number, Number]
Whole = Annotated[int, Field(strict=True, ge=0)]


def asset_program_fault(name: Any) -> str | None:
    """Why a scene cannot name an asset by this path, or None when it can. Its file is looked for later."""
    if not isinstance(name, str):
        return f"a scene names an asset by its program's path as text, such as 'street_lamp.gw.py', not {name!r}"
    path = PurePosixPath(name)
    if ("\\" in name or path.is_absolute() or PureWindowsPath(name).drive or ".." in path.parts
            or path.as_posix() != name or any(ord(c) < 32 or 0xD800 <= ord(c) < 0xE000 for c in name)):
        return (f"a scene's assets are beside or below its own program: {name!r} must be a path from there with "
                "forward slashes and no .., such as 'street_lamp.gw.py' or 'props/street_lamp.gw.py'")
    if name.lower().endswith(".scene.gw.py"):
        return f"a scene places assets, and {name!r} is a scene"
    if not name.endswith(".gw.py"):
        return f"a scene names an asset by its .gw.py program, not {name!r}"
    return None


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("params", "shared", check_fields=False)
    @classmethod
    def _plain(cls, value: dict) -> dict:
        for name, v in value.items():
            if fault := plain_fault(name, finite=True) or plain_fault(v, finite=True):
                raise ValueError(f"{name!r} {fault}")
        return value


class SceneTargets(_Model):
    draw_calls: Whole | None = None
    triangles: Whole | None = None
    warn: list[Literal["draw_calls", "triangles"]] | None = Field(
        default=None, description="the targets a miss only warns of; each is one the scene gives")

    @model_validator(mode="after")
    def _warned(self):
        if self.warn is not None:
            given = [name for name in ("draw_calls", "triangles") if getattr(self, name) is not None]
            if not self.warn or len(set(self.warn)) != len(self.warn) or not set(self.warn) <= set(given):
                raise ValueError("warn names each target the scene gives at most once")
        return self


Channel = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=0, le=1)]
RGB = tuple[Channel, Channel, Channel]


class Environment(_Model):
    """Opt-in world settings. RGB is linear, sun is a unit direction *toward* the light in scene axes."""

    sky: RGB
    sun: Three
    sun_color: RGB
    sun_strength: float = Field(strict=True, allow_inf_nan=False, ge=0, le=FLOAT32_MAX)
    fog: RGB | None = None
    fog_distance: float | None = Field(default=None, strict=True, allow_inf_nan=False, gt=0, le=FLOAT32_MAX)

    @model_validator(mode="after")
    def _world(self):
        if not math.isclose(math.hypot(*self.sun), 1., abs_tol=1e-6):
            raise ValueError("sun must be a unit direction toward the light")
        if (self.fog is None) != (self.fog_distance is None):
            raise ValueError("fog and fog_distance must be given together")
        if self.fog_distance is not None and max(1 / self.fog_distance, 1.69773235 * self.fog_distance) > FLOAT32_MAX:
            raise ValueError("fog_distance must give a finite engine depth and density")
        return self


class _Placed(_Model):
    key: str | None = Field(default=None, pattern=NamePattern)
    asset: Whole = Field(description="the asset placed, by its row in `assets`, counted from 0")
    at: Three = Field(description="metres, in the scene's frame")
    turn: Three = Field(description="degrees, as a part's turn")


class _Scene(_Model):
    """What a plan and a record share."""

    scene: str = Field(pattern=NamePattern)
    params: dict[str, Any]
    shared: dict[str, Any]
    assets: list
    placements: list
    targets: SceneTargets | None = None
    environment: Environment | None = None

    @model_validator(mode="after")
    def _counts(self):
        if not self.placements:
            raise ValueError("the scene places no asset")
        for what, rows in (("assets", self.assets), ("placements", self.placements)):
            if len(rows) > LIMITS[f"scene_{what}"]:
                raise ValueError(f"the scene has {len(rows):,} {what}, and at most {LIMITS[f'scene_{what}']:,} fit")
        keys = [p.key.casefold() for p in self.placements if p.key is not None]
        if len(keys) != len(set(keys)):
            raise ValueError("placement keys must be unique in a scene, ignoring case")
        for i, p in enumerate(self.placements):
            if p.asset >= len(self.assets):
                raise ValueError(f"placement {i} is of asset {p.asset}, which the scene does not have")
        return self


class PlannedPlacement(_Placed):
    params: dict[str, Any] = Field(description="this placement's own values, which win over the shared ones")


class ScenePlan(_Scene):
    """What a scene program returned, before any of its assets' programs has run."""

    greenware: Literal["scene-plan-1"]
    assets: list[str]
    placements: list[PlannedPlacement]

    @field_validator("assets")
    @classmethod
    def _programs(cls, names: list[str]) -> list[str]:
        for name in names:
            if fault := asset_program_fault(name):
                raise ValueError(fault)
        return names


class SceneAsset(_Model):
    asset: str = Field(pattern=NamePattern)
    program: str = Field(description="its program's path, from the scene's own program")
    params: dict[str, Any] = Field(description="every parameter it is built with")
    source: str = Field(pattern=_SHA256_RE)


class ScenePlacement(_Placed):
    pass


class SceneRecord(_Scene):
    """A scene: plain data, written as <scene>.scene.json. Distinct assets are in order of first use."""

    greenware: Literal["scene-1"]
    source: str = Field(pattern=_SHA256_RE)
    frame: Frame
    assets: list[SceneAsset]
    placements: list[ScenePlacement]

    @model_validator(mode="after")
    def _distinct(self) -> "SceneRecord":
        if len({a.source for a in self.assets}) != len(self.assets):
            raise ValueError("two of the scene's assets have one source id")
        if list(dict.fromkeys(p.asset for p in self.placements)) != list(range(len(self.assets))):
            raise ValueError("the scene's assets are not in the order they are first placed")
        return self
