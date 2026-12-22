"""Left hand, mm. Inward compression and roll share the palm frame."""
import numpy as np
from greenware.motion import rotate
ROOT = np.array([24.,-25.,-7.])
LENGTHS = (46.,33.,25.)
# Base through tip. Keep palm mount stable, roll the pad onto curled fingers.
# Each row is yaw, pitch and nail roll in the hand frame.
OPEN = np.array([[-38,13,55],[-16,6,63],[-4,4,66]],float)
FIST = np.array([[-58,43,92],[6,59,146],[60,3,169]],float)
def thumb_chain(amount):
    if not 0<=amount<=1: raise ValueError('expected curl from zero to one')
    # Keep the thumb clear while the long fingers close.
    t=max(0.,(amount-.34)/.66)
    amount=t*t*(3-2*t)
    pose=OPEN+(FIST-OPEN)*amount
    pose[:,0]-=np.array([11,24,26])*4*amount*(1-amount)
    pose[:,1]+=np.array([4,16,23])*4*amount*(1-amount)
    x,y,z=np.eye(3)
    frames=[rotate(z,yaw)@rotate(y,pitch)@rotate(x,roll) for yaw,pitch,roll in pose]
    joints=[ROOT]
    for basis,length in zip(frames,LENGTHS):joints.append(joints[-1]+basis[:,0]*length)
    return np.array(joints),frames

def finger_curl(amount):
    # Fold the long fingers first, leaving space for opposition.
    u=min(amount/.785,1.)
    return 1-(1-u)**1.15
