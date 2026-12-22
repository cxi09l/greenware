"""The bare left hand under the gloves. Frame in mm, +X fingers, +Z back of the hand, -Y thumb.

Every ring loft goes to `a.sample_surface(group, points, faces)`; the caller mirrors, places
and skins it. Groups are 'palm', 'digits', 'thumb_web' and 'nails'.
"""
from opposition import thumb_chain,LENGTHS,finger_curl
import numpy as np
from greenware.motion import rotate

X,Y,Z=np.eye(3)
def tube(a,group,rows,n=18,power=1):
    # Each ring has its own moving frame. End cap winding follows segment direction.
    t=np.arange(n)*np.pi*2/n
    unit=lambda v:np.sign(v)*abs(v)**power
    co,si=unit(np.cos(t)),unit(np.sin(t))
    points=np.vstack([c+u*co[:,None]+v*si[:,None] for c,u,v in rows])
    faces=[]
    for j in range(len(rows)-1):
        for i in range(n):
            b=j*n+i; c=j*n+(i+1)%n
            faces.extend(((b,c,c+n),(b,c+n,b+n)))
    q=len(points)-n
    for i in range(1,n-1):faces.extend(((0,i+1,i),(q,q+i,q+i+1)))
    a.sample_surface(group,points,faces)

def volume(a,name,origin,R,rows,power=.84):
    tube(a,name,[(origin+R @ np.array([x,y,z]),R @ Y*w,R @ Z*h) for x,w,h,y,z in rows],power=power)

def hand(a,angle,curl,wrist):
    W=np.array([wrist,0.,0.])
    B=rotate(Y,angle)
    def point(x,y,z):return W+B @ np.array([x,y,z])
    # The back of the hand has a low crest. Palm and thumb pad stay full in side view.
    volume(a,'palm',W,B,[
        (-13,35,29,0,0),(0,39,29,0,0),(12,39,27,0,0),(34,44,25,-3,-1),
        (53,49,24,-2,0),(78,52,23,-1,0),(91,51,21,-1,0),(100,44,15,-4,1),
        (105,29,9,-8,2),(107,15,5,-10,3)],.76)
    # Each finger has its own segment lengths, spread and curl.
    def digit(origin,R,lengths,r,angles,frames=None):
        rows=[]
        for j,(l,deg) in enumerate(zip(lengths,angles)):
            r0=r*[1.,.89,.79][j]
            center=origin
            old=R
            R=frames[j] if frames else R @ rotate(Y,deg)
            # Leave room on both sides of the joint for the inside of the
            # bend. Carry the outer knuckle over the crease on the bisector.
            for f,k in ([(0,.96),(.39,1),(.61,.94)] if j<2 else
                        [(0,.95),(.44,1),(.62,1.01),(.79,.92),(.93,.69),(1,.21)]):
                A=(old+R)*.5 if f==0 and j else R
                rows.append((center+R @ X*l*f,A @ Y*r0*k,A @ Z*r0*k*.95))
            if j==2:
                volume(a,'nails',center,R,[(l*.29,r*.23,.85,0,r0*.91),
                    (l*.42,r*.52,1.3,0,r0*.88),(l*.74,r*.47,1.2,0,r0*.83),
                    (l*.85,r*.28,.8,0,r0*.76)],.67)
            origin=center+R @ X*l
        tube(a,'digits',rows,n=12)
    c=finger_curl(curl)
    for i,(x,y,lengths,r,spread) in enumerate([(95,-37,[44,27,22],12,-8),
            (99,-12,[47,30,23],12.5,-2),(96,13,[44,28,22],11.5,4),(86,36,[38,22,19],10,11)]):
        digit(point(x,y,-1),B @ rotate(Z,spread*(1-c)),
             lengths,r,[5+c*(81+i*2),6+c*89,4+c*58])
    # Opposition moves around the palm. Rotate the nail separately from
    # the bend so it faces away from the contact patch.
    joints,bases=thumb_chain(curl)
    thumb=point(*joints[0])
    frames=[B @ basis for basis in bases]
    # The base of the thumb sits inside the palm.
    volume(a,'thumb_web',thumb,frames[0],[
        (-10,11,12,0,0),(3,20,20,0,0),(18,24,21,0,0),
        (30,21,18,0,0),(40,17,16,0,0),(46,14,14,0,0)],.94)
    digit(thumb,frames[0],LENGTHS,14.7,[0,0,0],frames)
