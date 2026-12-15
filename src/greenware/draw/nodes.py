"""Moving parts: each starts a node of its own, and the parts on it ride in its node. Attachment points are
nodes too, empty ones, each in the node its part rides in.

A node's frame is its moving part's place in the asset at rest, so the joint's pivot is the node's origin
and its axis is in the node's own frame. A part on a moving part rides in that part's node unless it moves
itself, so a joint can sit on a joint. Parts that ride in no node stay in the asset's root."""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass

import numpy as np

from greenware.draw.mesh import rotation
from greenware.record.frames import facing_basis
from greenware.record.schema import SOCKET, MovesRecord, PartsRecord


@dataclass
class Node:
    name: str  # its group's name, numbered within the group when it has several moving parts; unique
    part: int  # the moving part
    parent: str | None  # the parent node's name; None for the asset's root
    world: np.ndarray  # 4x4: the node's frame in the asset at rest (program frame, metres)
    moves: MovesRecord


def node_names(record: PartsRecord) -> dict[int, str]:
    """Each moving part's node name, by part id: a part with an explicit `key=`
    keeps that durable name regardless of declaration order; otherwise a group's only unnamed moving part
    takes the group's name, and several unnamed moving parts in one group number within the group in declared
    order. Names that clash with each other or with the asset are refused."""
    moving = [p for p in record.parts if p.moves is not None]
    unnamed = [p for p in moving if p.key is None]
    total = {g: sum(1 for p in unnamed if p.group == g) for g in {p.group for p in unnamed}}
    seen: dict[str, int] = {}
    names: dict[int, str] = {}
    for p in moving:
        if p.key is not None:
            names[p.id] = p.key
        elif total[p.group] == 1:
            names[p.id] = p.group
        else:
            seen[p.group] = seen.get(p.group, 0) + 1
            tail = f"_{seen[p.group]}"
            names[p.id] = p.group[: 64 - len(tail)] + tail
    owner: dict[str, int] = {}
    for part, name in names.items():
        if name == record.asset:
            raise ValueError(f"part {part}'s node would be named {name}, the asset's own name; rename its group or key")
        if name in owner:
            raise ValueError(f"moving parts {owner[name]} and {part} would both be named {name}; rename a group or key")
        owner[name] = part
    return names


def part_keys(record: PartsRecord) -> list[str]:
    """Each part's key, by part id: what the sidecar's attachment and joint rows name a part by. It is the part's own
    `key=`, or comes from its group: the group's first part without one has the group's name, and the n-th
    `<group>#<n>`. So a part declared later never changes an earlier one's key, nor does one of another group or
    one with its own key. If some part's own key is the group's name, the first is `<group>#1`."""
    given = {p.key for p in record.parts if p.key is not None}
    seen: Counter[str] = Counter()
    keys = []
    for p in record.parts:
        if p.key is not None:
            keys.append(p.key)
            continue
        seen[p.group] += 1
        n = seen[p.group]
        keys.append(p.group if n == 1 and p.group not in given else f"{p.group}#{n}")
    return keys


def nodes(record: PartsRecord, worlds: list[np.ndarray]) -> tuple[list[Node], list[str | None]]:
    """The nodes in part order (a parent before its children), and for each part the node it rides in."""
    names = node_names(record)
    out: list[Node] = []
    rides: list[str | None] = []
    for p in record.parts:
        if p.moves is not None:
            name = names[p.id]
            out.append(Node(name, p.id, rides[p.on] if p.on is not None else None, worlds[p.id], p.moves))
            rides.append(name)
        else:
            rides.append(rides[p.on] if p.on is not None else None)
    return out, rides


@dataclass
class Socket:
    name: str  # socket_<the attachment point's name>
    attachment: str  # the attachment point's name, which is also its role
    part: int
    parent: str | None  # the node it rides in; None for the asset's root
    world: np.ndarray  # 4x4: its frame in the asset at rest (program frame, metres)


def sockets(record: PartsRecord, worlds: list[np.ndarray], rides: list[str | None], joints: list[Node]) -> list[Socket]:
    """Each attachment point: placed in its part's frame, riding in the node its part rides in."""
    parents = record.bone_of_parts() if record.bones else rides
    def key(name):
        return name.casefold() if record.bones else name

    taken = {key(record.asset), *(key(n.name) for n in joints), *(key(b.name) for b in record.bones or [])}
    out = []
    for a in record.attachments or []:
        name = SOCKET + a.name
        if key(name) in taken:
            raise ValueError(f"attachment point {a.name}'s node would be named {name}, which another node has")
        taken.add(key(name))
        place = np.eye(4)
        place[:3, 3] = a.at
        if a.facing is not None:
            place[:3, :3] = facing_basis(a.facing, a.up)
        elif a.turn is not None:
            place[:3, :3] = rotation(a.turn)
        out.append(Socket(name, a.name, a.on, parents[a.on], worlds[a.on] @ place))
    return out


def motion(moves: MovesRecord, amount: float) -> np.ndarray:
    """The 4x4 move in the node's own frame: `amount` metres along a slide, or degrees about a hinge."""
    axis = np.asarray(moves.axis, dtype=np.float64)
    m = np.eye(4)
    if moves.kind == "slide":
        m[:3, 3] = axis * amount
        return m
    a = math.radians(amount)
    k = np.array([[0.0, -axis[2], axis[1]], [axis[2], 0.0, -axis[0]], [-axis[1], axis[0], 0.0]])
    m[:3, :3] = np.eye(3) + math.sin(a) * k + (1.0 - math.cos(a)) * (k @ k)
    return m
