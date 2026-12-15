"""A copper-capped cedar footbridge. The tread plane is the placement datum."""
import numpy as np

from greenware import Asset, bevel, box, cut, cylinder, declare, draw, geom, join, loft, mesh, revolve

PARAMS = {"span": 4.0, "clear_width": 1.4, "lantern_strength": 1.24,
          "blaze": "#C93122", "seed": 51,
          "ramps": declare.toggle(True, describe="Add a 1.20 m cedar approach at each deck end, dropping 60 mm.")}


def cedar_map(seed):
    # Quarter-sawn boards with wandering latewood lines and occasional knots.
    rng = np.random.default_rng(seed)
    r, s = np.mgrid[0:384, 0:768]
    u, v = s / 768, r / 384
    bend = v + .009 * np.sin(6.283185 * (u + 3*v)) + .004 * np.cos(6.283185 * (2*u - v))
    knots = 0.
    for x, y in [(.22, .44), (.79, .83), (.65, .12)]:
        d = ((u-x)/.036)**2 + ((v-y)/.023)**2
        bend += (v-y) * .89 * np.exp(-d * .23)
        knots += np.exp(-d*3) * 40 + np.exp(-d*.45) * 9 * np.cos(d * 6)
    t = 2*np.pi*bend
    variation = (10*np.sin(7*t) + 7*np.sin(16*t) + 5*np.cos(44*t)
                 - 17*(.5 + .5*np.sin(34*t + 3*np.cos(9*t)))**6
                 + rng.normal(0, 2, (384, 1)) + rng.normal(0, 2, u.shape) - knots)
    return np.clip([209, 137, 79] + variation[:, :, None], 0, 255).astype(np.uint8)


def timber(shape, axis, tone, index):
    """Carry grain along each timber, even across bevels and sloping braces."""
    d = draw(shape)
    length = np.array(axis, dtype=float)
    length /= np.linalg.norm(length)
    side = np.cross(length, (0, 0, 1) if abs(length[2]) < .95 else (0, 1, 0))
    side /= np.linalg.norm(side)
    other = np.cross(side, length)
    p, n = d.positions, d.normals
    ends = abs(n @ length) > .86
    cross = np.where(abs(n @ side) > .65, p @ other, p @ side)
    uv = np.column_stack((np.where(ends, p @ side, p @ length) / 2.32 + index*.383,
                          np.where(ends, p @ other, cross) / .58 + index*.177))
    warmth = np.array([tone, .93*tone, .89*tone])
    paint = warmth * np.where(ends, .67, 1.)[:, None]
    return mesh(p, d.indices, normals=n, uv0=uv, colors=paint)


def eased(size, radius=.005, at=(0, 0, 0)):
    return bevel(box(*size), radius, segments=1, at=at)


def blaze(a, post, direction, seed, half_depth):
    # Three short brush strokes. Each edge has its own bristle marks.
    rng = np.random.default_rng(seed)
    for z, height, colour in ((.672, .033, "chalk"), (.602, .094, "vermilion"),
                              (.532, .033, "chalk")):
        w = .056
        h = height / 2
        def edge(x, y):
            return (x + rng.uniform(-.004, .004), y + x*.04 + rng.uniform(-.002, .002))
        outline = [edge(x, -h) for x in np.linspace(-w, w, 8)]
        outline += [edge(w, y) for y in np.linspace(-h, h, 8)[1:-1]]
        outline += [edge(x, h) for x in np.linspace(w, -w, 8)]
        outline += [edge(-w, y) for y in np.linspace(h, -h, 8)[1:-1]]
        a.part(loft([outline, outline], .0014, turn=(90, 0, 0)),
               group="trail_mark", material=colour, on=post,
               at=(0, direction*half_depth, z), turn=180 if direction == 1 else 0)


def lamp(a, post, top, label):
    def add(s, role, z, group="lamp_housing", x=0., y=0.):
        return a.part(s, material=role, group=group, on=post, at=(x, y, top+z))
    add(eased((.176, .166, .032), .004), "patina", .016)
    add(loft([(.158, .152), (.124, .124)], .034), "copper", .032)
    add(eased((.147, .147, .018), .003), "patina", .075)
    glass = add(eased((.115, .115, .175), .009), "amber", .1715, "lantern_glass")
    a.attach("light_" + label, on=glass, at=(0, 0, 0), facing=(0, 0, -1), up=(0, 1, 0))
    for x in (-.061, .061):
        for y in (-.061, .061):
            add(box(.014, .014, .175), "patina", .1715, x=x, y=y)
    for z in (.118, .226):
        add(cut(box(.134, .134, .009), box(.116, .116, .015)), "copper", z)
    add(eased((.176, .176, .021), .003), "patina", .2695)
    add(loft([(.174, .174), (.075, .075), (.041, .041)], .085), "patina", .280)
    add(revolve([(0., 0.), (.030, 0.), (.030, .010), (.016, .015),
                 (.020, .034), (0., .049)], sides=10), "copper", .365)


def approaches(a, p, width, depth):
    """Two flush 1:20 approaches. The sockets on the original span stay fixed."""
    run, rise, boards = 1.20, .060, 8
    slope, pitch = rise/run, run/boards
    length = float(np.hypot(run, rise))
    beam_depth = .117
    for sign, end in ((-1, "near"), (1, "far")):
        angle = float(-sign*np.degrees(np.arctan(slope)))
        edge = sign*p.span/2
        def station(distance, x=0, drop=0):
            return (x, edge + sign*distance, -slope*distance-drop)

        # Plumb end cuts let the sloped boards abut the original deck exactly.
        def sawn(size, radius):
            piece = draw(eased(size, radius))
            points, normals = piece.positions.copy(), piece.normals.copy()
            points[:, 2] -= sign*slope*points[:, 1]
            normals[:, 1] += sign*slope*normals[:, 2]
            normals /= np.linalg.norm(normals, axis=1)[:, None]
            return mesh(points, piece.indices, normals=normals)

        for i in range(boards):
            begin = i*pitch + (.0025 if i else 0.)
            finish = (i+1)*pitch - (.0025 if i+1 < boards else 0.)
            d = (begin+finish)/2
            tread = sawn((width, finish-begin, depth), .004)
            part = a.part(timber(tread, (1, 0, 0), .95-.055*((i*7)%4), 70+sign*i),
                          group="ramp_"+end, material="cedar", at=station(d, drop=depth/2),
                          key=f"approach_{end}_{i}")
            for side in (-1, 1):
                a.part(cylinder(.009, .0018, sides=8, turn=(angle, 0, 0)),
                       group="ramp_heads", material="patina",
                       at=station(d, side*(p.clear_width/2-.058)))
            if i == boards-1:
                a.attach("approach_"+end, on=part, at=(0, sign*(run-d), depth/2-slope*(run-d)),
                         facing=(0, sign, 0), up=(0, 0, 1))

        for j in (-1, 0, 1):
            bearer = sawn((.168, run-.018, beam_depth), .007)
            a.part(timber(bearer, (0, sign, -slope), .49, 25+j+sign), group="ramp_bearers",
                   material="cedar", at=station(run/2, j*(p.clear_width/2+.033), depth+beam_depth/2))
        sill = sawn((width-.065, .164, .098), .006)
        a.part(timber(sill, (1, 0, 0), .50, 85+sign), group="ramp_sills",
               material="cedar", at=station(run-.109, drop=depth+beam_depth+.049))

        # Centre a rotated box half its thickness down the surface normal.
        # Its top edge coincides with Z=0 at the deck and Z=-rise at the bank.
        surface = np.asarray(station(run/2))
        normal = np.array((0., sign*rise, run))/length
        center = surface - normal*depth/2
        a.collider(box(width, length, depth), name="walkable_"+end, at=tuple(center),
                   turn=(angle, 0, 0))


def build(p):
    a = Asset("bridge")
    a.material("cedar", base_map=cedar_map(p.seed), base_color="#FFFFFF", roughness=.78)
    a.material("patina", base_color="#314947", metallic=.46, roughness=.50)
    a.material("copper", base_color="#CE8445", metallic=.57, roughness=.39)
    a.material("amber", base_color="#EB8930", glow="#FFAC47",
               glow_strength=p.lantern_strength, roughness=.35)
    a.material("vermilion", base_color=p.blaze, roughness=.86)
    a.material("chalk", base_color="#FBDDA7", roughness=.92)
    x_axis, y_axis, z_axis = (1, 0, 0), (0, 1, 0), (0, 0, 1)

    # A plank sits directly beneath every post, including the two at midspan.
    count = max(11, 2*round((p.span/.16-1)/2)+1)
    pitch, gap, depth = p.span/count, .006, .066
    station = (p.span - 2*pitch)/2
    half_post, half_depth = .088, (pitch-gap)/2 - .007
    rail_x = p.clear_width/2 + half_post
    width = 2*(rail_x + half_post + .033)
    top, shoe = 1.096, .058
    upper, lower = .973, .195
    # (centre height, shoulder width/height, tenon width/height)
    rails = [(upper, .136, .122, .077, .085), (lower, .108, .092, .057, .059)]
    rng = np.random.default_rng(p.seed + 99)
    for i in range(count):
        y = (i-(count-1)/2)*pitch
        edge = i in (0, count-1)
        plank = eased((width, pitch - gap*(.5 if edge else 1), depth), .0045)
        if edge:
            y += np.sign(y)*gap/4
        board = a.part(timber(plank, x_axis, rng.uniform(.71, 1), i), group="deck",
                       material="cedar", at=(0, y, -depth/2), key=f"plank_{i}")
        if i == count//2:
            mid_board = board
        for sign in (-1, 1):
            a.part(cylinder(.009, .0018, sides=8), on=board, group="deck_heads",
                   material="patina", at=(sign*(p.clear_width/2-.058), 0, depth/2))
    for label, y, facing in (("entry", -p.span/2, -1), ("center", 0, 1), ("exit", p.span/2, 1)):
        a.attach(label, on=mid_board, at=(0, y, depth/2), facing=(0, facing, 0), up=z_axis)
    a.collider(box(width, p.span, depth), name="walkable", at=(0, 0, -depth/2))
    for i in (-1, 0, 1):
        beam = eased((.202, p.span-.018, .235), .011)
        a.part(timber(beam, y_axis, .51, i+43), group="stringers", material="cedar",
               at=(i*(rail_x-.055), 0, -depth-.235/2))
    for i in (-1, 1):
        pad = eased((width+.014, .294, .130), .011)
        a.part(timber(pad, x_axis, .43, 55+i), group="sills", material="cedar",
               at=(0, i*station, -depth-.235-.065))

    # Mill two open, rectangular mortises, allowing 0.5 mm on each face.
    post = cut(eased((2*half_post, 2*half_depth, top-shoe), .009, at=(0, 0, (top+shoe)/2)),
               *[box(tw+.001, 2*half_depth+.004, th+.001, at=(0, 0, z))
                 for z, w, h, tw, th in rails])
    aperture = draw(post).positions
    for z, w, h, tw, th in rails:
        for side in (-1, 1):
            corners = np.isclose(aperture[:, 0], side*(tw+.001)/2)
            corners &= np.isclose(abs(aperture[:, 2]-z), (th+.001)/2)
            assert np.sum(corners) >= 4, "The mortise must pass through the post"
    for sign, bank in ((-1, "west"), (1, "east")):
        x = sign * rail_x
        a.collider(box(2*half_post, 2*(station+half_depth), upper+.061),
                   name=bank+"_guard", at=(x, 0, (upper+.061)/2))
        for j, end in ((-1, "near"), (0, "middle"), (1, "far")):
            label = bank+"_"+end
            y = j*station
            member = a.part(timber(post, z_axis, .79, 3*j+sign), at=(x, y, 0),
                            group=label, material="cedar", key=label+"_post")
            a.part(eased((2*half_post, 2*half_depth, shoe), .004), group="post_feet",
                   material="patina", on=member, at=(0, 0, shoe/2))
            for z in (upper, lower, shoe/2):
                axis = "+x" if sign > 0 else "-x"
                a.part(cylinder(.022, .008, axis=axis, sides=8), group="washers",
                       material="patina", on=member, at=(sign*half_post, 0, z))
                a.part(cylinder(.012, .009, axis=axis, sides=6), group="pins",
                       material="copper", on=member, at=(sign*(half_post+.008), 0, z))
            if j:
                lamp(a, member, top, label)
                blaze(a, member, j, p.seed+5*j+sign, half_depth)
            else:
                a.part(eased((.176, .163, .023), .003), group="pier_caps", material="patina",
                       on=member, at=(0, 0, top+.0115))
                a.part(loft([(.172, .159), (.044, .044)], .058),
                       group="pier_caps", material="copper", on=member, at=(0, 0, top+.023))

        # The rail core runs uninterrupted, projecting 26 mm past each end post.
        bay = station-2*half_depth
        for k, (z, w, h, tw, th) in enumerate(rails):
            core = eased((tw, 2*(station+half_depth+.026), th), .0035)
            shouldered = join(core, *[eased((w, bay, h), .008, at=(0, j*station/2, 0))
                                      for j in (-1, 1)])
            a.part(timber(shouldered, y_axis, .94 if k == 0 else .62, 45+k+sign),
                   group=bank+("_handrail" if k == 0 else "_sill_rail"),
                   material="cedar", at=(x, 0, z))

        # A row of mountain peaks, with the brace ends cut horizontal to seat on the rails.
        z0 = lower + rails[1][2]/2
        z1 = upper - rails[0][2]/2
        stride = (bay-.062)/4
        for j in (-1, 1):
            for i in range(4):
                step = (stride-.082) * (1 if i % 2 else -1)
                y = j*station/2 + (i-1.5)*stride
                bottom = np.asarray(geom.profile_rect(.064, .082, bevel=.005)) + (0, -step/2)
                summit = np.asarray(geom.profile_rect(.064, .082, bevel=.005)) + (0, step/2)
                brace = loft([bottom, summit], z1-z0)
                a.part(timber(brace, (0, step, z1-z0), .62 + .058*i, i+9*j+sign),
                       group="braces", material="cedar", at=(x, y, z0))

    surface = {"deck": "wood", "deck_heads": "metal", "braces": "wood"}
    if p.ramps:
        approaches(a, p, width, depth)
        surface.update(ramp_near="wood", ramp_far="wood", ramp_heads="metal")
    a.gameplay(surface=surface)
    a.targets(triangles={0: 16000}, closed=["deck", "stringers", "braces", "west_near",
                                         "east_near", "east_handrail", "west_handrail"])
    return a
