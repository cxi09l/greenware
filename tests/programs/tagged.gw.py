"""M0-15's asset: two stalks with leaves, every leaf tagged with named values that fill the UV sets.

Two roots give two wind beats (0 and 0.034..). The leaves carry `dry` and the program's own `gloss` and
`mass`, so with `phase`, `kind` and `part` the values fill TEXCOORD_1 to TEXCOORD_3. The numbers are chosen
to show any loss on the way into an engine:
- no value is round, and on every leaf a set's x and y differ (but for leaf 2's kind and part, both 2),
  so a swapped channel shows;
- the y channels (`dry`, `part`, `mass`) hold numbers far from 0.5, so a V flip left in place shows;
- `gloss` is negative throughout and `mass` is above a thousand, so a clamp, a 16-bit store or a half
  float shows.
The stalks set none of them, so they store 0."""
from greenware import Asset, ribbon, stem

PARAMS = {"leaves": 12}


def build(p):
    asset = Asset("tagged")
    n = p.leaves
    for s, x in enumerate((-0.06, 0.06)):
        stalk = asset.part(stem(0.5, (0.012, 0.004), bend=10), group="culm", material="bark", at=(x, 0, 0),
                           turn=(0, 0, 180 * s))
        k = [s * n + i for i in range(n)]
        asset.parts(ribbon(0.07, 0.03), group="leaf", material="leaf", on=stalk,
                    along=[0.25 + 0.7 * i / (n - 1) for i in range(n)],
                    turn=[(50.0, 0.0, 137.5 * i) for i in range(n)],
                    values={"dry": [0.0131 + 0.00731 * j for j in k],
                            "gloss": [-0.7037 + 0.0217 * j for j in k],
                            "mass": [1234.5678 + 3.3719 * j for j in k]})
    return asset
