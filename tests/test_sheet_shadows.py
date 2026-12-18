"""Review tiles suppress self-shadowing without losing real cast shadows."""
import numpy as np
import pytest

from greenware import box, draw, sphere
from greenware.view.device import SUN, drawing
from greenware.view.scene import batch


def surface(shape, offset):
    mesh = draw(shape)
    return batch(mesh.positions + offset, mesh.normals, mesh.indices, colour=(.6, .6, .6, 1), auxiliary=False)


@pytest.mark.parametrize("device", ["auto", "cpu"])
def test_tile_filter_avoids_self_shadows_and_keeps_cast_shadows(device):
    with drawing(device) as gpu:
        ball = gpu.upload(surface(sphere(.11, rings=68, segments=136), np.zeros(3)))
        plate = gpu.upload(surface(box(.32, .32, .01), [0, 0, -.005]))
        blocker = gpu.upload(surface(sphere(.035, rings=48, segments=80), .072 * SUN))

        def tile(parts, shadows=True):
            return np.asarray(gpu.tile(parts, np.zeros(3), .28, (0, 0, 1),
                                       width_m=.36, shadows=shadows), dtype=np.int16)

        # Look inside the silhouette, safely away from the terminator.
        yy, xx = np.ogrid[-127.5:128, -127.5:128]
        centre = xx*xx + yy*yy < 30**2
        cost = (tile([ball], False) - tile([ball])).max(axis=-1)[centre]
        assert (cost > 5).mean() < .005, (cost.max(), cost.mean())
        # The blocker is off-centre. Its shadow is centred on the plate.
        plain = tile([plate])
        covered = tile([plate, blocker])
        assert ((plain - covered).min(axis=-1)[centre] > 15).sum() > 500
