"""Riveted weathering-steel through truss. X east, tread z=0, metres."""
from greenware import Asset, box, cylinder, mesh
import numpy as np
from math import pi

PARAMS={"span":28.0, "bays":8}
def build(p):
    a=Asset("trestle")
    for key,colour,r,m in [
        ('oxide','#8D412B',.67,.41),('flange','#AF5B38',.49,.48),
        ('girder','#503832',.66,.35),('cap','#CDAC88',.9,0),
        ('asphalt','#403D3E',.96,0),('galv','#A79C8C',.37,.7),
        ('signal','#ECB245',.74,0),('stripe','#EFE1BD',.91,0)]:
        a.material(key,base_color=colour,roughness=r,metallic=m)
    def panel(group,mat,pos,dims):
        a.part(box(*dims),group=group,material=mat,at=pos)
    def member(A,B,w,d,key='oxide'):
        # I section in the plane of each side truss.
        A,B=np.array(A),np.array(B)
        if A[0]!=B[0] and A[2]!=B[2]:
            inset=(B-A)*.031
            A,B=A+inset,B-inset
        e=B-A
        x=e/np.linalg.norm(e)
        y=np.array([0.,1.,0.])
        z=np.cross(x,y)
        def plate(W,H,D,Z,mat):
            pts=[m+u*y*W/2+(v*H/2+Z)*z for m in (A+x*D,B-x*D) for u,v in ((-1,-1),(1,-1),(1,1),(-1,1))]
            faces=[(0,2,1),(0,3,2),(4,5,6),(4,6,7)]
            for j in range(4):
                i=(j+1)%4
                faces.extend([(j,i,i+4),(j,i+4,j+4)])
            a.part(mesh(pts,faces,crease_deg=35),group='steel',material=mat)
        plate(.015+w*.18+d*.029+(.021 if w>.20 and d<.22 else 0),d-.048,.006,0,key)
        for side in (-1,1):plate(w,.026,.004,side*(d-.024)/2,'flange')
    n=int(p.bays)
    half=p.span/2
    pitch=p.span/n
    panel('deck','cap',(0,0,-.20),(p.span-.014,6.56,.32))
    panel('road','asphalt',(0,0,-.02),(p.span-.01,5.55,.04))
    for y in (-2.41,-.08,.08,2.41):
        panel('paint','signal' if abs(y)<1 else 'stripe',(0,y,.002),(p.span-.101,.093,.004))
    for x in (-half,half):
        panel('bearing','cap',(x,0,-3.23),(1.2,7.6,4.78))
        panel('bearing','cap',(x,0,-.68),(1.5,7.9,.32))
        panel('joint','galv',(x,0,.006),(.083,5.52,.014))
    for i in range(n+1):
        x=i*pitch-half
        panel('transom','girder',(x,0,-.448),(.21,6.98,.212))
        if 0<i<n:panel('header','oxide',(x,0,4.62),(.18,6.46,.205))
    for side in (-1,1):
        y=3.1*side
        panel('curb','cap',(0,2.88*side,.094),(p.span,.23,.19))
        panel('barrier','galv',(0,2.83*side,.72),(p.span,.103,.198))
        member((-half,y,-.13),(half,y,-.13),.32,.45,'girder')
        member((-half+pitch,y,4.62),(half-pitch,y,4.62),.32,.36)
        for i in range(n+1):
            x=i*pitch-half
            if 0<i<n:
                member((x,y,.08),(x,y,4.54),.206,.245)
                panel('panel','oxide',(x,y,4.49),(.50,.265,.54))
            panel('panel','oxide',(x,y,.18),(.54,.27,.78))
            for j in range(2):
                panel('rivet','galv',(x+.16*(j*2-1),y,.395),(.044,.308,.045))
            if i<n:
                high=i%2
                member((x,y,.19+high*4.34),(x+pitch,y,.19+(1-high)*4.34),.172+.036*high,.206+.007*high)
                panel('post','galv',(x+pitch/2,2.91*side,.481),(.09,.075,.83))
                panel('reflector','stripe',(x+pitch/2,2.91*side,.94),(.12,.085,.12))
        for x in (-half,half):
            panel('hazard','girder',(x,side*2.992,1.03),(.098,.40,1.14))
            for k in range(4):
                a.part(box(.13,.39,.122),at=(x,side*2.995,.655+k*.23),
                    turn=(-21*side,0,0),group='hazard',material='signal')
    # Crossed roof wind braces with staggered heights and paired fixed bearings.
    def tie(A,B,r,mat):
        A,B=np.array(A),np.array(B)
        t=(B-A)/np.linalg.norm(B-A)
        u=np.cross(t,np.array([1.,0.,0.]))
        u=u/np.linalg.norm(u)
        v=np.cross(t,u)
        pts=[end+r*(u*np.cos(j*pi/4)+v*np.sin(j*pi/4)) for end in (A,B) for j in range(8)]
        tri=[]
        for j in range(8):
            k=(j+1)%8
            tri.extend([(j,k,k+8),(j,k+8,j+8)])
        for j in range(1,7):tri.extend([(0,j+1,j),(8,8+j,9+j)])
        a.part(mesh(pts,tri,crease_deg=28),material=mat,group='tie')
    for i in range(1,n-1):
        x=i*pitch-half
        for s in (-1,1):
            h=4.628+.052*s
            tie((x,-s*3.09,h),(x+pitch,s*3.09,h),.034,'girder')
            panel('splice','oxide',(x+pitch/2,s*3.1,4.72),(.414,.333,.198))
    for s in (-1,1):
        for i in range(n+1):
            x=i*pitch-half
            for z in ([.238,.535,4.373,4.646] if 0<i<n else [.238,.535]):
                for d in (-1,1):
                    tie((x+.189*d,2.939*s,z),(x+.189*d,3.261*s,z),.033,'girder')
        for z in (.627,.795):
            panel('rail','galv',(0,s*2.78,z),(p.span-.15,.052,.043))
        for t in (-1,1):
            panel('seat','girder',(half*t,s*2.921,-.452),(.61,.47,.193))
            for k in range(4):
                panel('plate','galv',(half*t,s*2.921,-.505+.039*k),(.684,.523,.013))
    return a
