"""CPU-only survey and float32 surface checks, with drawing disabled."""
import sys
from pathlib import Path


def guard(event, args):
    if event == "import" and args[0].split(".")[0] in {"greenware","moderngl","wgpu","bpy","playwright"}:
        raise RuntimeError("No drawing in geometry checks")
    if event in {"subprocess.Popen","os.system","socket.connect"}:
        raise RuntimeError("No external jobs in geometry checks")


sys.addaudithook(guard)

import runpy
import numpy as np
from math import cos, sin, radians
from channel import placements, channel


def connected(groups):
    """Weld chart seams and verify that every lamp and strip meets its support."""
    import manifold3d as solids
    pieces, bodies = [], []
    for _, _, key, v, f, *_ in groups:
        shell = solids.Mesh(np.ascontiguousarray(v, dtype='f4'), np.ascontiguousarray(f, dtype='u4'))
        shell.merge()
        body = solids.Manifold(shell)
        assert not body.is_empty() and body.volume()>0., (key, body.status())
        bodies.append((key, body))
        pieces.extend(body.decompose())
    labels = np.arange(len(pieces))
    bounds = np.array([body.bounding_box() for body in pieces])
    lo, hi = bounds[:,:3], bounds[:,3:]
    for i, body in enumerate(pieces):
        nearby = np.all(lo[:i] <= hi[i]+.001, axis=1) & np.all(hi[:i] >= lo[i]-.001, axis=1)
        for j in np.flatnonzero(nearby):
            if labels[i]!=labels[j] and body.min_gap(pieces[j], .002)<.001:
                labels[labels==labels[j]] = labels[i]
    assert len(np.unique(labels))==1, "A service component is floating"
    return len(pieces), bodies


def landings(assets, rows):
    """Both jetties meet the quay and every marked pad remains clear."""
    def placed(name):
        model, _, position, turn = next(row for row in rows if row[1] == name)
        return [(key, body.rotate((0,0,turn)).translate(position))
                for key,body in assets[model][2]]

    quay = placed('port_quay')
    bounds = np.array([body.bounding_box() for _,body in quay])
    linked = set()
    for label, body in placed('meridian_station'):
        box = np.array(body.bounding_box())
        nearby = np.all(bounds[:,:3] <= box[3:]+.001, axis=1)
        nearby &= np.all(bounds[:,3:] >= box[:3]-.001, axis=1)
        for i in np.flatnonzero(nearby):
            key, support = quay[i]
            if body.min_gap(support, .002) < .001:
                assert not key.startswith('deck_'), (key,label,'pad occupied')
                if label.startswith('jetty_'):
                    linked.add(label.split('_')[1])
    assert linked == {'1','2'}, ('missing station link', linked)
    print('Both jetties attached, landing pads clear')


def opening(triangles):
    """Minimum radius to any point of the gate, including the middle of chords."""
    p = triangles[:,:, [0,2]]
    d = np.roll(p,-1,axis=1)-p
    cross = p[:,:,0]*d[:,:,1] - p[:,:,1]*d[:,:,0]
    assert not ((np.min(cross,axis=1)>0) | (np.max(cross,axis=1)<0)).any()
    t = -np.sum(d*p,axis=2)/np.maximum(np.sum(d*d,axis=2),1.e-9)
    return np.linalg.norm(p+t.clip(0.,1.)[:,:,None]*d,axis=2).min()


def channel_top(triangles, radius):
    """Return the highest point of the dock clipped to the full launch slot."""
    p = triangles.reshape(-1, 3)
    heights = p[np.abs(p[:,0])<=radius,2]
    top = heights.max(initial=-np.inf)
    d = np.roll(triangles,-1,axis=1).reshape(-1,3) - p
    for x in (-radius, radius):
        split = ((p[:,0]-x)*(p[:,0]+d[:,0]-x)<0)
        hit = p[split,2]+d[split,2]*(x-p[split,0])/d[split,0]
        top = max(top,hit.max(initial=-np.inf))
    return top


def verify(name):
    parts = runpy.run_path(str(Path(__file__).with_name(name+'.gw.py')))['geometry']()
    groups = list(parts.groups())
    count, bodies = connected(groups)
    triangles_by_group = []
    triangles = 0
    faults = []
    for group, role, key, p,f,n,uv,col in groups:
        p = p.astype('f4').astype(float)
        triangles_by_group.append(p[f])
        triangles += len(f)
        assert np.isfinite(p).all() and np.isfinite(uv).all()
        assert col.min()>=0 and col.max()<=1
        assert np.max(abs(np.linalg.norm(n,axis=1)-1)) < .0001
        a,b,c = p[f].transpose(1,0,2)
        axis = np.cross(b-a,c-a)
        area = np.linalg.norm(axis,axis=1)
        vote = (n[f]*axis[:,None,:]).sum(axis=2) / np.maximum(area[:,None], 1.e-15)
        a,b,c = uv[f].astype('f4').astype(float).transpose(1,0,2)
        u, v = b-a, c-a
        uvarea = u[:,0]*v[:,1] - u[:,1]*v[:,0]
        for label, mask in (("texture", abs(uvarea)<1.e-12), ("flat", area < 1.e-8),
                            ("back", vote.min(axis=1)<=0)):
            if mask.any():
                i = np.flatnonzero(mask)[0]
                faults.append((key,role,label,int(mask.sum()),p[f[i]].round(3),vote[i].round(3)))
    cloud = np.vstack(triangles_by_group)
    print(name,triangles,'triangles',len(parts.stock),'parts',count,'connected solids')
    for fault in faults:
        print(*fault)
    assert not faults
    return cloud, triangles, bodies


def check(names):
    rows = list(placements())
    plan = channel()
    assert len({r[1] for r in rows}) == len(rows)
    assets = {name:verify(name) for name in names}
    if {'port','viaduct'} <= assets.keys():
        landings(assets, rows)
    drawn = 0
    highest = -np.inf
    radius = np.inf
    for model, key, pos, turn in rows:
        if model not in assets:
            continue
        p, n, _ = assets[model]
        drawn += n
        a = radians(turn)
        world = p @ np.array([[cos(a), sin(a), 0], [-sin(a), cos(a), 0], [0,0,1]]) + pos
        if model=='crossing':
            radius = min(radius, opening(p))
            assert radius >= plan['clearRadius']
            assert abs(p[:,:,1]).max() <= plan['gateHalfDepth']
        elif model in ('relay','pilot'):
            limit = plan['relayRadius' if model=='relay' else 'markerRadius']
            assert np.linalg.norm(p,axis=2).max() < limit, key
        else:
            highest = max(highest, channel_top(world, plan['dock']['halfWidth']))
            assert highest < plan['dock']['floor'], (key,highest)
            assert np.abs(world[:,:,1]).max() < plan['dock']['stern'], key
    if np.isfinite(highest):
        print('Highest dock point within launch slot',round(float(highest),2))
    if np.isfinite(radius):
        print('Smallest gate radius',round(float(radius),2))
    print('Triangles stored',sum(t[1] for t in assets.values()),'drawn',drawn)


if __name__ == '__main__':
    check(sys.argv[1:] or sorted({row[0] for row in placements()}))
