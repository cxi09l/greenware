"""Café staff in an apron, serving. Faces -Y."""
import palette as P
from figures import person
from greenware import declare
from kit import Build

PARAMS = {"woman": declare.toggle(False), "height": declare.number(1.7, 1.45, 1.95, unit="m")}


def build(p):
    b = Build("barista")
    if p.woman:
        shirt, apron, skin, hair, style = "#8C93AB", "#6D363A", "#BF8366", "#332B35", "bun"
    else:
        shirt, apron, skin, hair, style = "#C6CACB", "#244A57", "#B07550", "#27232D", "short"
    height = p.height*(.96 if p.woman else 1.)
    u, _ = person(b, height, shirt, "#2F3449", skin, hair, arms=("serve", "serve"), style=style,
                  turn=9 if p.woman else -11)
    b.box(apron, (0, -.5*u, 4.78*u), (1.08*u, .07*u, 1.72*u), "satin")
    b.box(apron, (0, -.47*u, 3.5*u), (1.34*u, .08*u, 1.5*u), "matte")
    b.box(P.TIMBER_DARK, (0, -.5*u, 4.1*u), (1.36*u, .09*u, .13*u), "satin")
    for s in (-1, 1):
        b.rod(apron, (s*.46*u, -.53*u, 5.6*u), (s*.55*u, -.16*u, 6.22*u), .065*u, "satin", 6)
    if p.woman:
        for s in (-1, 1):
            b.orb("#F6C873", (s*.42*u, -.08*u, 6.72*u), .045*u, "brass", 7, 5)
    return b.asset()
