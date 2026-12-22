from plane import *
from evaluate import check
h,w=240,384
pose=dict(position=dict(x=0,y=0,z=0),angles=dict(x=0,y=-180,z=0),fov=50,distance=5)
def sample(hole=False):
    y,x=np.mgrid[:h,:w]
    background=np.stack([80+x//4,120+y//6,200-x//6],axis=-1).astype(np.uint8)
    scene=background.copy()
    z=np.full((h,w),10.,np.float32)
    z[:,125:164]=2
    scene[:,125:164]=[235,20,0]
    scene[:30,125:164]=0
    return scene,z,background
scene,z,gt=sample()
plane=BackPlane(pose,True,(scene,)*3,z)
assert abs(plane.distance-10)<1e-5
# Center cannot see background under the red object. Reveal a 12px strip
# inside that occluded area. Compare against a withheld analytical ramp.
gap=np.zeros((h,w),bool)
gap[50:190,152:164]=True
a=scene.copy()
a[gap]=0
m=a.copy()
m[gap]=[255,0,255]
out,mix,_=plane.render(pose,(a,a,m))
assert np.array_equal(out[~gap],scene[~gap])
mae=np.abs(out[gap].astype(float)-gt[gap]).mean()
assert mae<12 and mix[gap].min()>.8 and out[gap,0].max()<155
print('Hidden ramp MAE, min weight',mae,mix[gap].min())
# 8px translation of the plane at depth 10, exact inverse sampling.
delta=8*2*plane.distance*plane.tx/w
move={**pose,'position':dict(x=-delta,y=0,z=0)}
ref=plane.project(pose)[0]
shift=plane.project(move)[0]
err=float((ref[:,8:]-shift[:,:-8]).abs().max())
assert err<.0001
assert np.array_equal(plane.render(pose,(a,a,m))[0],out)
print('Plane shift max error, center identical',err)
# No donor if fully transparent. Never introduce color when data unavailable.
try:
    BackPlane(pose,True,(a,a,m),np.zeros_like(z))
except ValueError:
    print('Rejected invalid depth')
else:
    raise AssertionError()
