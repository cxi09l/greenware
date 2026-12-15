"""At magnification a curved surface must not cast its own triangles onto its highlight."""
import numpy as np
import pytest

from greenware import draw, sphere
from greenware.view.device import SUN, camera, drawing
from greenware.view.scene import batch


def _ball(radius, centre):
    d = draw(sphere(radius, rings=68, segments=136))
    return batch(d.positions + centre, d.normals, d.indices, colour=(.52, .52, .52, 1), auxiliary=False)


@pytest.mark.parametrize("device", ["auto", "cpu"])
def test_a_smooth_convex_part_has_no_grid_in_a_close_picture_and_still_takes_other_shadows(device):
    # A small round part of a much larger object. A point anywhere on its sunlit
    # surface can see the sun. The other ball is exactly between it and the sun.
    centre = np.zeros(3)
    base = _ball(.11, centre)
    occluder = _ball(.034, SUN * .25)
    cam, eye = camera(centre, (0, 0, 1), .75, .125)
    light, _ = camera(centre, SUN, 4., 1.5)
    with drawing(device) as gpu:
        part, cover = gpu.upload(base), gpu.upload(occluder)

        def image(shadows, casters):
            return np.asarray(gpu.view([part], cam, eye, light, (320, 320), shadows=shadows,
                                       casters=casters), dtype=np.int16)

        clear = image(False, [part])
        lit = image(True, [part])
        shaded = image(True, [part, cover])
    # Omit the antialiased outermost contour. Inspect both flanks in the interior.
    y, x = np.ogrid[-159.5:160, -159.5:160]
    interior = x*x + y*y < 136**2
    cost = np.max(clear - lit, axis=-1)[interior]
    assert cost.mean() < .04
    assert np.count_nonzero(cost > 5) < .001 * len(cost), (int((cost > 5).sum()), cost.max(), cost.mean())
    assert np.count_nonzero((lit - shaded).min(axis=-1)[interior] > 15) > 500
