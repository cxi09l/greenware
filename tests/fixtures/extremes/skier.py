"""A family of skiers: the values every skier shares, declared once."""
from greenware import declare

SKIER = declare.family("skier", height=declare.number(1.78, 1.5, 2.0, step=0.01, unit="m", describe="standing height"),
                       coat=declare.color("#C03020", describe="jacket colour"))
