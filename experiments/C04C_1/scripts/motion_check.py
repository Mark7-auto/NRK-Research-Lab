"""Depth-proxy compensated RGB residuals. Sample stride 3, never ground truth."""
import numpy as np
import torch
from c04c_common import camera_basis_t, view_tans

def compare(prev, now, hf):
    q, old_z, a, b, old_src = prev
    p, z, c, d, src = now
    if p == q:
        return dict(hold=True, p0=float(np.abs(c.astype(float)-a).mean()), p3=float(np.abs(d.astype(float)-b).mean()))
    h,w=z.shape
    tx,ty=view_tans(w,h,p['fov'],hf)
    y,x=np.mgrid[0:h:3,0:w:3]
    valid=np.isfinite(z[y,x]) & (z[y,x]>.05)
    y,x=y[valid],x[valid]
    def basis(p):
        return [t.numpy() for t in camera_basis_t(p,torch.device('cpu'))]
    o,r,u,f=basis(p)
    v,l,t,g=basis(q)
    vec=o-v+z[y,x,None]*(f+(((x+.5)*2/w-1)*tx)[:,None]*r+((1-(y+.5)*2/h)*ty)[:,None]*u)
    dot=lambda axis:(vec*axis).sum(1)
    depth=dot(g)
    tx,ty=view_tans(w,h,q['fov'],hf)
    i=np.floor((1+dot(l)/depth.clip(.05)/tx)*w/2).astype(int)
    j=np.floor((1-dot(t)/depth.clip(.05)/ty)*h/2).astype(int)
    ok=(depth>.05)&(i>=0)&(i<w)&(j>=0)&(j<h)
    i,j=i.clip(0,w-1),j.clip(0,h-1)
    ok &= np.abs(old_z[j,i]-depth)<.03*depth
    repaired=lambda s:(s==1)|(s==2)
    region=ok & (repaired(src[y,x])|repaired(old_src[j,i]))
    diff=lambda a,c: float(np.abs(c[y[region],x[region]].astype(float)-a[j[region],i[region]]).mean()) if region.any() else None
    return dict(hold=False, n=int(region.sum()), p0=diff(a,c), p3=diff(b,d))
