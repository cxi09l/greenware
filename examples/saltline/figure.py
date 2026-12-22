"""The shared humanoid base for Redline and Afterglow. Design dimensions in mm, +Z up, forward -Y."""
import numpy as np
from greenware import Asset, geom

from costume import dress_fitted, tuck
from hand import hand
from head import head, shape_neck, skin_tone
from marks import MARKS
from outfits import _bind
from refit import settle
from relief import relief
from sculpt import sculpt
from wardrobe import Surfaces


def _ease(u):
    t = np.clip(u, 0, 1)
    return t * t * (3 - 2 * t)


def slim_shoulder(body, M):
    """Draw Redline's shoulder in around the upper arm axis, most over the top.

    The arm joint stays where it is. With the arm lowered, the top of the shoulder
    sets how wide he looks, so its height in the bind pose sets that width.
    """
    shoulder, height = M['left_upper_arm'][0], M['left_upper_arm'][2]
    q = body.copy()
    u = np.abs(q[:, 0]) - shoulder
    dy, dz = q[:, 1], q[:, 2] - height
    bump = np.clip(1 - ((u - 30) / 170) ** 2, 0, 1) ** 2
    bump *= _ease((dz + 150) / 60) * _ease((180 - np.abs(dy)) / 40)
    up = np.clip(dz / np.maximum(np.hypot(dy, dz), 1), -1, 1)
    # Share taken out of the radius: .42 over the top, .24 at front and back, .08 beneath.
    amount = np.where(up >= 0, .24 + .18 * up, .24 + .16 * up)
    factor = 1 - amount * bump
    q[:, 1] = dy * factor
    q[:, 2] = height + dz * factor
    return q


def skeleton(a, M, top):
    """The 21 joints, each bone running from its landmark to the next."""
    frames, bones = {}, {}

    def chain(names, parent, tip):
        for i, k in enumerate(names):
            start = M[k]
            end = M[names[i + 1]] if i + 1 < len(names) else tip
            frame = frames.get(parent, np.eye(4))
            at = (np.linalg.inv(frame) @ np.r_[start * .001, 1])[:3]
            kw = dict(at=at, toward=geom.bone_toward(frame, end - start))
            bones[k] = a.bone(k, on=bones.get(parent), length=np.linalg.norm(end - start) * .001, role=k, **kw)
            frames[k] = geom.bone_world_frame(frame, **kw)
            parent = k

    chain(['hips', 'spine', 'chest', 'neck', 'head'], None, np.array([0, 0, top]))
    for side in ['left_', 'right_']:
        chain([side + k for k in ['shoulder', 'upper_arm', 'lower_arm', 'hand']], 'chest', M[side + 'tip'])
        chain([side + k for k in ['upper_leg', 'lower_leg', 'foot', 'toes']], 'hips', M[side + 'toes'] + [0, -43, 0])
    return bones


def figure(subject, colorway, *, detail='web'):
    a = Asset(subject)
    f = subject == 'afterglow'
    M = {k: np.array(v) for k, v in MARKS[subject].items()}
    bones = skeleton(a, M, (1740 if f else 1920) - 14)
    surfaces = Surfaces(a, bones['hips'], M, detail)
    surfaces.material('body_skin', base_color='#ffffff', roughness=.6 if f else .55)

    def add(group, material, q, faces, weights, *, colors=None, kind='skin'):
        used, faces = np.unique(faces, return_inverse=True)
        q = q[used]
        surfaces.part(group, material, (q - M['hips']) * .001, faces.reshape(-1, 3), weights=weights(q),
                      colors=None if colors is None else colors[used], kind=kind)

    def skin_bind(q):
        return _bind(q, M, follow_head=True)

    web = detail != 'source'
    q, faces = sculpt(M, f, 12. if web else 7.)
    body = shape_neck(relief(q, M, f), M, f)
    body = settle(body) if f else slim_shoulder(body, M)
    color = skin_tone(np.zeros(len(body)), f)
    # Only skin the clothes leave in view is kept: the collar and, on Redline, the arms.
    # Both run on under the neckline and armholes, where the skin is drawn in beneath the
    # clothes, so an opening shows skin and not the inside of an empty garment.
    surfaces.material('hand_lining', base_color='#3D3150' if f else '#322D36', roughness=.72,
                      double_sided=True)
    collar = (body[:, 2] > M['neck'][2] - 95.) & (abs(body[:, 0]) < (103. if f else 114.))
    exposed = collar[faces].all(axis=1)
    covered = (body[:, 2] > M['neck'][2] - 100.) & (abs(body[:, 0]) < 150.)
    if not f:
        x = abs(body[:, 0])
        shoulder = M['left_upper_arm']
        arm = (x > shoulder[0] - 165.) & (x < M['left_hand'][0] - 24.) & (body[:, 2] > shoulder[2] - 119.)
        exposed |= arm[faces].all(axis=1)
        covered |= (x < shoulder[0] - 40.) & (body[:, 2] > shoulder[2] - 119.)
    kept = np.zeros(len(body), bool)
    kept[faces[exposed]] = True
    covered &= kept & (body[:, 2] < M['head'][2] - 45.)
    worn = tuck(body, faces, covered, subject, M)
    add('body', 'body_skin', worn, faces[exposed], skin_bind, colors=color)
    head(surfaces, M, subject, body, faces, web=web)

    for s, side in [(1, 'left_'), (-1, 'right_')]:
        glove = side + 'hand'

        class Palm:
            def sample_surface(self, group, points, faces):
                if f and group == 'nails':
                    return  # The wardrobe lays painted nails on these fingers.
                q = points * (.84 if f else 1.) * np.array([s, 1, 1]) + M[glove]
                if s < 0:
                    faces = [(a, c, b) for a, b, c in faces]
                # Under the clothes the hand is the glove's lining and hides and closes with it.
                add('gloves', 'hand_lining', q, np.asarray(faces), lambda q: {glove: np.ones(len(q))})

        hand(Palm(), 0, .12, 0)
    dress_fitted(surfaces, M, subject, colorway, body, faces)
    surfaces.finish()
    return a
