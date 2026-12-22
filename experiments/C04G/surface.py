from common import *
import torch
import torch.nn.functional as F
from c04c_common import DEVICE
def ramp(x):
    v=x.clamp(0,1)
    return v*v*(3-2*v)
def box(t,r):
    return F.avg_pool2d(t[None,None],2*r+1,1,r,count_include_pad=False)[0,0]
def expand(t,r):
    return F.max_pool2d(t[None,None],2*r+1,1,r)[0,0]
class Surface:
    """Map a photo patch onto its supporting surface for X translation only."""
    def __init__(self,k,pose,base,horizontal):
        v,m,photo,z,u,t,c=inputs(k)
        h,w=base.shape[:2]
        self.h,self.w=h,w
        self.f=f=(w if horizontal else h)*.5/np.tan(np.radians(pose['fov']/2))
        scale=m['intrinsic'][0]/f
        x=(u-photo.width/2)/scale+w/2
        y=(t-photo.height/2)/scale+h/2
        source=photo.transform((w,h),Image.Transform.AFFINE,(scale,0,photo.width/2-scale*w/2,0,scale,photo.height/2-scale*h/2),Image.Resampling.BICUBIC)
        ref=np.asarray(source).astype('f')/255
        # Reject the dark floating splats when estimating the true surface.
        ix=x.astype(int).clip(0,w-1)
        iy=y.astype(int).clip(0,h-1)
        ok=(x>=0)&(x<w)&(y>=0)&(y<h)&(z>.05)&(v['opacity']>0)&(np.abs(c-ref[iy,ix]).mean(1)<.065)
        ids=(iy*w+ix)[ok]
        def scatter(weights):
            return torch.as_tensor(np.bincount(ids,weights=weights,minlength=w*h).reshape(h,w),device=DEVICE,dtype=torch.float32)
        density=scatter(None)
        inv=scatter(1/z[ok])
        area=box(density,3)
        dep=box(inv,3)/area.clamp_min(.001)
        # Fill sparse support, never missing whole regions.
        self.inv=torch.where(area>.08,dep,box(inv,8)/box(density,8).clamp_min(.001))
        ref=torch.tensor(ref,device=DEVICE)
        self.ref=ref
        obs=torch.tensor(base,device=DEVICE).float()/255
        # Only neighborhoods of automatically verified incorrect occluders.
        confirmed=np.load(ROOT/'data'/(k+'safe.npy'))
        seeds=torch.zeros_like(area)
        seeds[iy[confirmed],ix[confirmed]]=1
        radius=round(55/scale*4)
        limit=box(expand(seeds,radius),10)
        # Color range filter in reference coordinates. No mixing across contrasting material.
        total=ref.clone()
        mass=torch.ones_like(area)
        for dy in (-4,-2,0,2,4):
            for dx in (-4,-2,0,2,4):
                if dx==dy==0:continue
                q=ref.roll((dy,dx),(0,1))
                wt=torch.exp(-((q-ref)**2).sum(2)/.012-(dx*dx+dy*dy)/24)
                mass+=wt
                total+=q*wt[...,None]
        self.soft=total/mass[...,None]
        lum=ref.mean(2)
        missing=(ref-obs).mean(2)
        seed=ramp((box(missing,2)-.028)/.06)*ramp((lum-.19)/.05)
        # A patch must have a broad bright interior connected to a verified site.
        # Avoid propagation across hair, delicate straps or fine strands.
        barrier=lum<.22
        for axis in (0,1):
            barrier |= abs(ref-ref.roll(1,axis)).amax(2)>.12
        open_region=(~barrier).float()
        wide=-expand(-open_region,3)
        reach=expand(seeds,6)*wide
        for _ in range(radius//2):
            reach=expand(reach,2)*wide
        same=box(expand(reach,4),2)
        confidence=box(expand(seed,10),6)*limit*same
        self.weight=confidence*ramp((lum-.18)/.06)*ramp((ref.amax(2)-.275)/.055)*ramp(box(density,6)/.13)
        self.x=torch.arange(w,device=DEVICE)[None,:].expand(h,w).float()
        self.y=torch.arange(h,device=DEVICE)[:,None].expand(h,w).float()
    def apply(self,pose,frame):
        assert pose['angles']==dict(x=0,y=-180,z=0) and pose['position']['z']==pose['position']['y']==0
        # Project reference samples with their measured inverse depth, then refine inverse lookup.
        dx=self.f*pose['position']['x']
        target=self.x+dx*self.inv
        def grid(x):
            return torch.stack(((x+.5)*2/self.w-1,(self.y+.5)*2/self.h-1),2)[None]
        def sample(a,x):
            return F.grid_sample(a.permute(2,0,1)[None],grid(x),align_corners=False)[0].permute(1,2,0)
        idx=target.round().long().clamp(0,self.w-1)
        buf=torch.zeros_like(self.inv)
        buf.scatter_reduce_(1,idx,self.inv*(self.weight>.01),reduce='amax')
        # Permit a small expansion across sampling gaps only.
        approx=F.max_pool2d(buf[None,None],(1,5),1,(0,2))[0,0]
        inv=torch.where(buf>0,buf,approx)
        x=self.x-dx*inv
        hit=sample(torch.cat((self.soft,self.weight[...,None],self.inv[...,None]),2),x)
        reproj=(x+dx*hit[...,4]-self.x).abs()
        wt=hit[...,3]*(inv>0)*(1-ramp((reproj-.85)/1.8))
        # Smoothly restore the missing low-frequency color, not detail from another view.
        im=torch.tensor(frame,device=DEVICE).float()/255
        out=torch.lerp(im,hit[:,:,:3],wt[...,None])
        return (out*255+.5).byte().cpu().numpy(),wt.cpu().numpy()
