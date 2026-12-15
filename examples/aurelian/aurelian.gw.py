"""Aurelian, an open-frame capital ship. Front at -Y. Overall length 1,873 m."""
from greenware import declare
from shipyard import Press
from enamel import palette
from hull import spars
from transoms import gallery
from corona import stern
from city import capital, observatory
from signals import signals

arches = 6
PARAMS = {
    "detail": True,
    "beacons": True,
    "arches": declare.whole(arches, 3, 6, describe="Arch stations down each side of the ship."),
}


def assemble(beacons=True, count=arches):
    pattern = Press()
    spars(pattern)
    gallery(pattern, count)
    stern(pattern)
    capital(pattern)
    observatory(pattern)
    if beacons:
        signals(pattern)
    return pattern


def build(p):
    return assemble(p.beacons, p.arches).asset("aurelian", palette(p.detail))
