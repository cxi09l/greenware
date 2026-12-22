"""A corrugated cargo container."""
from greenware import declare
from kit import Build
from maritime import container

PARAMS = {"paint": "#DF834B", "length": declare.number(6.06, 3., 12.2, unit="m"),
          "height": declare.number(2.46, 2., 2.9, unit="m")}


def build(p):
    b = Build("container")
    container(b, p.paint, p.length, 2.42, p.height)
    return b.asset()
