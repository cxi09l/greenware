"""What an author may ask a view for, and the one resolved view each ask becomes.

An ask is a dict. It names a camera outright (`eye` and `target`), or relative to a named thing (`at`, a group or an
attachment point, with `from` and either `distance` or `fit`). Every ask becomes a resolved view (view/camera.py)
here, in the calling process, before anything is drawn. A wrong ask is refused with the key at fault and the next
step, in the same words through the SDK, the command line and MCP.
"""
from __future__ import annotations

import math
import numbers
from dataclasses import dataclass, field

import numpy as np

from greenware.errors import GreenwareError
from greenware.view import camera

ATTACHMENT_KEYS = ("attachment_labels", "attachment_facing")
KEYS = ("eye", "target", "at", "from", "distance", "fit", "up", "fov_deg", "ortho_height", "projection", "size",
        "label", *ATTACHMENT_KEYS)
MAX_VIEWS = 9
WHOLE_ASSET = "asset:all"
SHEET_KINDS = ("camera", "orbit", "sides", "parts")
SHEET_OVERLAYS = ("attachments", "colliders")
MIN_SIDE, MAX_SIDE = 64, 1024
MAX_LABEL = 80
MAX_REACH_M = 100_000.0  # no coordinate, distance or height beyond this
MIN_HEIGHT_M = 1e-6  # a view keeps six decimals of a metre: a smaller ortho_height would be saved as 0
MIN_FOV_DEG, MAX_FOV_DEG = 1.0, 170.0
DEFAULT_FROM = "front_right"
NAMES_SHOWN = 24

EXAMPLE = ('{"eye": [1.2, -2, 0.8], "target": [0, 0, 0.4]} or {"at": "lid", "from": "front_right", "fit": true}, '
           'with "lid" a group or an attachment point of the asset')


@dataclass
class Places:
    """Where the asset's named things are, in its own frame: each group's box at level 0, each attachment point's
    place at rest, and the whole asset's box."""
    groups: dict[str, tuple[np.ndarray, np.ndarray]] = field(default_factory=dict)
    points: dict[str, np.ndarray] = field(default_factory=dict)
    bounds: tuple[np.ndarray, np.ndarray] = (np.zeros(3), np.zeros(3))


def _refuse(message: str, next: str):
    raise GreenwareError("BAD_ARGUMENT", message, next)


def _said(value) -> str:
    """A wrong value as the author wrote it, cut short."""
    if value is None:
        return "null"
    if isinstance(value, str):
        text = f"the text {value!r}"
    else:
        text = repr(value)
    return text if len(text) <= 60 else text[:57] + "..."


def _g(x: float) -> str:
    return f"{x:.4g}"


def _finite(value) -> bool:
    """False for NaN, an infinity, and null: MCP's JSON carries a number that is not finite as null, so the three
    are one fault and are refused in the same words on every route. A whole number too large for a float is not
    finite either."""
    try:
        return value is not None and math.isfinite(value)
    except OverflowError:
        return False


EXAMPLES = {"distance": 2, "fov_deg": 40, "ortho_height": 1}  # a number to show in a step, when the text holds none


def _as_written(text: str, key: str) -> str:
    """The number a text holds, as the author should write it with no quotes; or an example when it holds none."""
    try:
        number = float(text.strip())
    except ValueError:
        return str(EXAMPLES.get(key, 1))
    if not math.isfinite(number):
        return str(EXAMPLES.get(key, 1))
    return text.strip() if len(text.strip()) <= 24 else f"{number:.6g}"


def _number(value, where: str, key: str) -> float:
    if value is not None and (isinstance(value, bool) or not isinstance(value, numbers.Real)):
        _refuse(f"{where}.{key} takes a number, and got {_said(value)}",
                f'write {key} as a number, with no quotes: "{key}": {_as_written(value, key)}'
                if isinstance(value, str) else f"give {key} a number, or leave {key} out for its default")
    if not _finite(value):
        _refuse(f"{where}.{key} is not a finite number", f"give {key} an ordinary number, or leave it out")
    return float(value)


def _vector(value, where: str, key: str) -> np.ndarray:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        _refuse(f"{where}.{key} takes three numbers [x, y, z], and got {_said(value)}",
                f'write {key} as a list in the asset\'s frame (metres, Z up, front -Y): "{key}": [0, -2, 1]')
    for part in value:
        if part is not None and (isinstance(part, bool) or not isinstance(part, numbers.Real)):
            _refuse(f"{where}.{key} takes three numbers [x, y, z], and got {_said(part)} among them",
                    f'write each number with no quotes: "{key}": [0, -2, 1]')
    if not all(_finite(part) for part in value):
        _refuse(f"{where}.{key} holds a number that is not finite", f"give {key} three ordinary numbers")
    vector = np.array([float(part) for part in value])
    if np.abs(vector).max() > MAX_REACH_M:
        if key == "up":
            _refuse(f"{where}.up is too large to read: {vector.tolist()}",
                    "use a shorter vector pointing in the same direction")
        _refuse(f"{where}.{key} reaches past {MAX_REACH_M:g} m: {vector.tolist()}",
                f"keep every number of {key} within {MAX_REACH_M:g} m of the origin")
    return vector


def _size(value, where: str) -> list[int]:
    sides = [value, value] if isinstance(value, numbers.Integral) and not isinstance(value, bool) else value
    if (not isinstance(sides, (list, tuple)) or len(sides) != 2
            or any(isinstance(s, bool) or not isinstance(s, numbers.Integral) for s in sides)):
        _refuse(f"{where}.size takes a whole number of pixels, or [width, height], and got {_said(value)}",
                'write size as 384 or as [480, 320], with no quotes')
    sides = [int(s) for s in sides]
    if min(sides) < MIN_SIDE or max(sides) > MAX_SIDE:
        _refuse(f"{where}.size is {_px(sides[0])} by {_px(sides[1])} px; each side is from {MIN_SIDE} to {MAX_SIDE} px",
                f"the largest size is [{MAX_SIDE}, {MAX_SIDE}] and the smallest [{MIN_SIDE}, {MIN_SIDE}]")
    return sides


def _px(side: int) -> str:
    """A side in pixels as a refusal says it: a number of many digits cut short."""
    text = str(side)
    return text if len(text) <= 12 else text[:9] + "..."


def _rounded(vector) -> list[float]:
    return [round(float(x), 6) + 0.0 for x in vector]


def _listed(names, *, limit: int = NAMES_SHOWN) -> str:
    names = list(names)
    if not names:
        return "none"
    more = len(names) - limit
    return ", ".join(names[:limit]) + (f" and {more} more" if more > 0 else "")


def _place(at, where: str, places: Places):
    """The named thing: ('group', name, centre, corners) or ('point', name, place, None)."""
    if not isinstance(at, str) or not at.strip():
        _refuse(f"{where}.at takes the name of a group or an attachment point, and got {_said(at)}",
                f"name one. The groups are {_listed(places.groups)}; the attachment points are {_listed(places.points)}")
    if at == WHOLE_ASSET:
        low, high = places.bounds
        return "asset", at, (np.asarray(low) + np.asarray(high)) / 2.0, camera.box_corners(low, high)
    kind, _, bare = at.partition(":")
    if kind in ("group", "point") and bare:
        found = places.groups if kind == "group" else places.points
        if bare not in found:
            what = "group" if kind == "group" else "attachment point"
            _refuse(f"{where}.at names the {what} {bare!r}, and the asset has none of that name",
                    f"the groups are {_listed(places.groups)}; the attachment points are {_listed(places.points)}")
        name = bare
    else:
        name = at
        if name in places.groups and name in places.points:
            _refuse(f"{where}.at is {name!r}, and the asset has both a group and an attachment point of that name",
                    f'say which: "at": "group:{name}" or "at": "point:{name}"')
        if name not in places.groups and name not in places.points:
            _refuse(f"{where}.at names {name!r}, and the asset has no group and no attachment point of that name",
                    f"the groups are {_listed(places.groups)}; the attachment points are {_listed(places.points)}")
        kind = "group" if name in places.groups else "point"
    if kind == "group":
        low, high = places.groups[name]
        return kind, name, (np.asarray(low) + np.asarray(high)) / 2.0, camera.box_corners(low, high)
    return kind, name, np.asarray(places.points[name], dtype=float), None


def _toward(value, where: str) -> tuple[np.ndarray, str]:
    """The direction from the thing toward the camera, and how a label says it."""
    if isinstance(value, str):
        if value not in camera.DIRECTIONS:
            _refuse(f"{where}.from takes a direction's name or [x, y, z], and got {_said(value)}",
                    f"the names are {', '.join(camera.DIRECTIONS)}; a corner looks down from 25 degrees above level")
        return camera.direction(value), value
    vector = _vector(value, where, "from")
    if float(np.linalg.norm(vector)) < 1e-9:
        _refuse(f"{where}.from is [0, 0, 0], which points nowhere",
                'give the direction from the thing toward the camera, such as "from": [1, -1, 0.5] or "from": "front"')
    return camera.unit(vector), " ".join(_g(x) for x in vector)


def attachment_options(ask: dict, where: str, places: Places | None = None) -> dict:
    """Validate marker selections and copy them into the resolved view."""
    options = {key: ask[key] for key in ATTACHMENT_KEYS if key in ask}
    for key, value in options.items():
        labels = key == "attachment_labels"
        names = value if labels else [value]
        example = ('give exact attachment names, such as ["grip", "clip"]' if labels
                   else 'give one exact name, such as "grip"')
        if not isinstance(names, list) or any(not isinstance(name, str) or not name.strip() for name in names):
            _refuse(f"{where}.{key} takes {'a list of names' if labels else 'one name'}, and got {_said(value)}",
                    example)
        if len(names) != len(set(names)):
            _refuse(f"{where}.{key} repeats an attachment name", "give each attachment name once")
        if places is not None:
            unknown = next((name for name in names if name not in places.points), None)
            if unknown is not None:
                _refuse(f"{where}.{key} names {unknown!r}, which is not an attachment point",
                        f"give exact names from this bundle: {_listed(places.points)}")
    if "attachment_labels" in options:
        options["attachment_labels"] = list(options["attachment_labels"])
    return options


def resolve_one(ask, where: str, places: Places, default_size: list[int]) -> dict:
    """One ask as one resolved view, or a refusal that names the key at fault."""
    import difflib

    if not isinstance(ask, dict):
        _refuse(f"{where} takes a dict of camera keys, and got {_said(ask)}", f"write each view as {EXAMPLE}")
    for key in ask:
        if key not in KEYS:
            near = difflib.get_close_matches(str(key), KEYS, n=1, cutoff=0.5)
            meant = f"; the nearest key is '{near[0]}'" if near else ""
            _refuse(f"{where} has no key {str(key)!r}{meant}", f"a view's keys are {', '.join(KEYS)}")
    for key, value in ask.items():
        if value is None and key not in ("distance", "fov_deg", "ortho_height"):  # a number says so itself, below
            _refuse(f"{where}.{key} is null", f"leave {key} out for its default, or give it a value")

    markers = attachment_options(ask, where, places)
    projection = ask.get("projection")
    if "projection" in ask and projection not in ("perspective", "orthographic"):
        _refuse(f"{where}.projection takes 'perspective' or 'orthographic', and got {_said(projection)}",
                'write "projection": "orthographic", or leave it out for a perspective view')
    if "fov_deg" in ask and "ortho_height" in ask:
        _refuse(f"{where} gives both fov_deg and ortho_height",
                "give fov_deg for a perspective view or ortho_height for an orthographic one, never both")
    if projection == "orthographic" and "fov_deg" in ask:
        _refuse(f"{where} asks for an orthographic view and gives fov_deg, which is a perspective view's",
                "give ortho_height in metres in its place, or fit, which works the height out")
    if projection == "perspective" and "ortho_height" in ask:
        _refuse(f"{where} asks for a perspective view and gives ortho_height, which is an orthographic view's",
                "give fov_deg in its place, or leave both out for 40 degrees")
    orthographic = projection == "orthographic" or "ortho_height" in ask
    fov = height = None
    if "ortho_height" in ask:
        height = _number(ask["ortho_height"], where, "ortho_height")
        if not MIN_HEIGHT_M <= height <= MAX_REACH_M:
            _refuse(f"{where}.ortho_height is {_g(height)} m; it is the height of the picture in metres, above zero",
                    f"give a height from {MIN_HEIGHT_M:g} to {MAX_REACH_M:g} m")
    elif not orthographic:
        fov = _number(ask.get("fov_deg", camera.DEFAULT_FOV_DEG), where, "fov_deg")
        if not MIN_FOV_DEG <= fov <= MAX_FOV_DEG:
            _refuse(f"{where}.fov_deg is {_g(fov)}; it is the vertical field of view in degrees",
                    f"give fov_deg from {MIN_FOV_DEG:g} to {MAX_FOV_DEG:g}, or ortho_height for an orthographic view")
    size = _size(ask["size"], where) if "size" in ask else list(default_size)
    shape = size[0] / size[1]
    up = None
    if "up" in ask:
        up = _vector(ask["up"], where, "up")
        if float(np.linalg.norm(up)) < 1e-9:
            _refuse(f"{where}.up is [0, 0, 0], which points nowhere",
                    'leave up out for +Z, or give a direction such as "up": [0, 1, 0]')
    if "label" in ask:
        label = ask["label"]
        if not isinstance(label, str) or not label.strip() or len(label) > MAX_LABEL or not label.isprintable():
            _refuse(f"{where}.label takes one line of text of up to {MAX_LABEL} characters, and got {_said(label)}",
                    f"give a label of 1 to {MAX_LABEL} characters, or leave label out for one that says what the view is")

    relative = [key for key in ("at", "from", "distance", "fit") if key in ask]
    absolute = [key for key in ("eye", "target") if key in ask]
    note = None
    if absolute and relative:
        _refuse(f"{where} gives {' and '.join(absolute)} together with {', '.join(relative)}",
                "give eye and target for a camera placed outright, or at with from and distance or fit: not both")
    if absolute:
        for key, other in (("eye", "target"), ("target", "eye")):
            if other not in ask:
                _refuse(f"{where} gives {key} without {other}",
                        f'give both, as [x, y, z] in metres: "eye": [1.2, -2, 0.8], "target": [0, 0, 0.4]. To aim at a '
                        'named part, give at in place of both')
        eye, target = _vector(ask["eye"], where, "eye"), _vector(ask["target"], where, "target")
        if orthographic and height is None:
            _refuse(f"{where} asks for an orthographic view from an eye and a target, with no ortho_height",
                    "give ortho_height, the height of the picture in metres")
        said = f"eye {' '.join(_g(x) for x in eye)} > {' '.join(_g(x) for x in target)}"
    elif "at" in ask:
        kind, name, centre, corners = _place(ask["at"], where, places)
        toward, way = _toward(ask.get("from", DEFAULT_FROM), where)
        fit = ask.get("fit", False)
        if not isinstance(fit, bool):
            _refuse(f"{where}.fit takes true or false, and got {_said(fit)}",
                    'write "fit": true, with no quotes, or give distance in metres')
        if fit and "distance" in ask:
            _refuse(f"{where} gives both distance and fit",
                    "give distance in metres, or fit: true to have the thing fill the frame, not both")
        if not fit and "distance" not in ask:
            _refuse(f"{where} aims at {name!r} with neither distance nor fit",
                    'give "distance" in metres from its centre, or "fit": true to have it fill the frame')
        if fit and kind == "point":
            _refuse(f"{where} asks to fit the attachment point {name!r}, and a point has no size to fit",
                    'give "distance" in metres from the point in place of fit')
        if fit and height is not None:
            _refuse(f"{where} gives both fit and ortho_height",
                    'fit works the height out: leave ortho_height out and write "projection": "orthographic", or give '
                    "distance in place of fit")
        if orthographic and height is None and not fit:
            _refuse(f"{where} asks for an orthographic view at a distance, with no ortho_height",
                    "give ortho_height, the height of the picture in metres, or fit: true to have it worked out")
        lens_up = up if up is not None else _default_up(toward)
        if up is not None:
            _across(up, toward, where)
        if fit:
            if orthographic:
                height = round(max(camera.fit_height(corners, centre, toward, lens_up, shape), 1e-6), 6)
                everything = np.concatenate([corners, camera.box_corners(*places.bounds)])
                reach = float(np.linalg.norm(np.asarray(places.bounds[1]) - np.asarray(places.bounds[0])))
                distance = camera.clear_distance(everything, centre, toward) + 0.05 * reach + 0.01
            else:
                distance = max(camera.fit_distance(corners, centre, toward, lens_up, fov, shape), 1e-4)
        else:
            distance = _number(ask["distance"], where, "distance")
            if not 0.0 < distance <= MAX_REACH_M:
                _refuse(f"{where}.distance is {_g(distance)} m; it is how far the camera stands from the thing",
                        f"give a distance above 0 and up to {MAX_REACH_M:g} m")
        eye, target = centre + toward * distance, centre
        if np.abs(eye).max() > MAX_REACH_M:
            # The saved camera must read back: no coordinate of an eye is past the reach an eye may be given.
            _refuse(f"{where} puts the eye past {MAX_REACH_M:g} m from the origin, at {_rounded(eye)}",
                    f"give a distance of {int(max(MAX_REACH_M - float(np.abs(centre).max()), 0.0) * 0.99)} m or "
                    "less, or aim at a nearer thing")
        said =f"{name} from {way} " + ("fit" if fit else f"{_g(distance)} m")
    else:
        _refuse(f"{where} names no camera: it has neither eye and target, nor at", f"write each view as {EXAMPLE}")
    if orthographic:
        said += f", ortho {_g(height)} m"

    eye, target = _rounded(eye), _rounded(target)
    if float(np.linalg.norm(np.subtract(eye, target))) < 1e-6:
        _refuse(f"{where}: the eye is at its target, {eye}, so the view has no direction",
                "give a larger distance" if "at" in ask else "move the eye or the target apart")
    if up is None:
        note = straight_note(eye, target)
        up = np.array([0.0, 1.0, 0.0]) if note else np.array([0.0, 0.0, 1.0])
    else:
        _across(up, np.subtract(eye, target), where)
    view = {"label": ask.get("label", said), "eye": eye, "target": target, "up": _rounded(camera.unit(up))}
    if orthographic:
        view["ortho_height"] = round(float(height), 6)
    else:
        view["fov_deg"] = round(float(fov), 6)
    view["size"] = size
    view.update(markers)
    if note:
        view["note"] = note
    return view


def straight_note(eye, target) -> str | None:
    """What a view with no up says when it looks straight down or up, and so takes +Y as its up."""
    straight = camera.looks_straight(eye, target)
    if not straight:
        return None
    return f"the view looks straight {straight}, so up defaulted to +Y: the asset's back is at the top of the picture"


def _default_up(toward) -> np.ndarray:
    return np.array([0.0, 1.0, 0.0]) if abs(camera.unit(toward)[2]) >= camera.STRAIGHT else np.array([0.0, 0.0, 1.0])


def _across(up, back, where: str) -> None:
    """Refuse an up that runs along the view: it cannot say which way the picture's top faces."""
    if float(np.linalg.norm(np.cross(camera.unit(up), camera.unit(back)))) < 1e-3:
        _refuse(f"{where}.up runs along the view, so it cannot say which way is up in the picture",
                'give an up across the view, such as "up": [0, 1, 0] for a view straight down, or leave up out')


def resolve(asks, places: Places, default_size: list[int], *, source: str = "views") -> list[dict]:
    """Every ask as a resolved view. `source` is how a refusal names the list: views[0], views[1], ..."""
    if not isinstance(asks, (list, tuple)) or not asks:
        _refuse(f"{source} takes a list of one or more views, and got {_said(asks)}", f"write each view as {EXAMPLE}")
    if len(asks) > MAX_VIEWS:
        _refuse(f"{source} holds {len(asks)} views; one picture holds {MAX_VIEWS} at most",
                f"ask for {MAX_VIEWS} or fewer, and the rest in a second call with another name")
    return [resolve_one(ask, f"{source}[{i}]", places, default_size) for i, ask in enumerate(asks)]

def checked_grid(grid: list[int], views: int) -> None:
    """Check capacity before layout; all occupied cells are in row-major order."""
    if len(grid) != 2 or any(not isinstance(n, numbers.Integral) or isinstance(n, bool) or n < 1 for n in grid):
        _refuse(f"grid takes [rows, columns], two positive whole numbers, and got {_said(grid)}",
                "give grid=[2, 3], or on the command line --grid 2 3, for two rows of three cells")
    if grid[0] * grid[1] > MAX_VIEWS:
        _refuse(f"grid has {grid[0] * grid[1]} cells; a picture holds {MAX_VIEWS} at most",
                f"give rows and columns with a product of {MAX_VIEWS} or less, such as grid=[3, 3]")
    if grid[0] * grid[1] < views:
        _refuse(f"grid has {grid[0] * grid[1]} cells for {views} views",
                f"give a grid with {views} to {MAX_VIEWS} cells, or ask for fewer views")


def sheet_grid(kind: str, views: int, grid: list[int] | None) -> list[int] | None:
    """The requested grid or the kind's default. A plain camera keeps its original flowing layout."""
    if grid is None:
        if kind == "parts":
            grid = [(views + 2) // 3, min(3, views)]
        else:
            grid = {"orbit": [3, 3], "sides": [2, 3]}.get(kind)
    if grid is not None:
        checked_grid(grid, views)
        return [int(n) for n in grid]
    return None


def shape_views() -> list[dict]:
    """Four elevations for proportions and two opposite corners for depth, saved as ordinary cameras."""
    return [{"at": WHOLE_ASSET, "fit": True, "from": side, "label": side.capitalize().replace("_", " "),
             **({} if "_" in side else {"projection": "orthographic"})}
            for side in ("front", "right", "front_right", "back", "top", "back_left")]


def sheet_asks(kind: str, views: list[dict] | None, groups: list[str]) -> list[dict]:
    """Resolve the preset's asks, with each supplied dict overriding its matching preset cell."""
    if kind == "camera":
        return views
    if kind == "orbit":
        rise = math.radians(camera.CORNER_RISE_DEG)
        presets = []
        sides = ("Front", "Front right", "Right", "Back right", "Back", "Back left", "Left", "Front left")
        for step, side in enumerate(sides):
            degrees = step * 45
            turn = math.radians(degrees)
            presets.append({
                "at": WHOLE_ASSET, "fit": True, "label": f"{side} · {degrees}°",
                "from": [math.sin(turn) * math.cos(rise), -math.cos(turn) * math.cos(rise), math.sin(rise)],
            })
    elif kind == "sides":
        presets = [{"at": WHOLE_ASSET, "fit": True, "projection": "orthographic",
                    "from": side, "label": side.title()}
                   for side in ("front", "right", "back", "left", "top", "bottom")]
    else:
        presets = [{"at": f"group:{group}", "fit": True, "projection": "orthographic", "label": group} for group in groups]
    if views is None:
        return presets
    if len(views) > len(presets):
        _refuse(f"{kind} has {len(presets)} cells to override and got {len(views)} views",
                f"give up to {len(presets)} view dictionaries with {{}} for an unchanged cell, "
                "or use kind='camera' for freely chosen views")
    return [_override(preset, views[i]) if i < len(views) else preset for i, preset in enumerate(presets)]


def _override(preset: dict, change: dict) -> dict:
    """An outright camera replaces preset aim. In a relative camera, overrides keep unspecified defaults."""
    if "eye" in change or "target" in change:
        return {"label": preset["label"], **change}
    merged = dict(preset)
    if "distance" in change:
        merged.pop("fit", None)
    if "fov_deg" in change:
        merged.pop("projection", None)
    return {**merged, **change}
