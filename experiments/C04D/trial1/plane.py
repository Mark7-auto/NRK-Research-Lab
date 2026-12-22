"""Fixed world-space far-plane texture, built once from the initial view."""
import sys, time, json
from pathlib import Path
import numpy as np
from PIL import Image
import torch
import torch.nn.functional as F
ROOT=Path(__file__).resolve().parent
BASE=ROOT.parent/'C04C_1'
sys.path.insert(0,str(BASE/'scripts'))
from c04c_common import (camera_basis_t, view_tans, DEVICE, PlyDepthAnisoProxy,
                          srgb_to_linear_t,linear_to_srgb_t)

def bundle(tag):
    return tuple(np.array(Image.open(BASE/folder/(tag+'__'+key+'.png')).convert('RGB'))
                 for folder,key in [('renders','p0'),('masks','blk'),('masks','mag')])

def trans(blk,mag):
    return ((mag[...,0]+mag[...,2]-blk[...,0]-blk[...,2])/2).clamp(0,1)

def tensor(x):
    return torch.as_tensor(x,device=DEVICE,dtype=torch.float32)

def rgb(x):
    return tensor(x)/255

def smooth(x):
    t=x.clamp(0,1)
    return t*t*(3-2*t)

class BackPlane:
    def __init__(self,pose,hf,base,depth):
        _,blk,mag=base
        h,w=self.shape=blk.shape[:2]
        self.hf=hf
        self.basis=camera_basis_t(pose)
        self.tx,self.ty=view_tans(w,h,pose['fov'],hf)
        self.pad=pad=min(192,round(.22*w))
        z=tensor(depth)
        b=rgb(blk)
        a=1-trans(b,rgb(mag))
        valid=(a>.97)&(z>.05)&torch.isfinite(z)
        if valid.sum()<64:
            raise ValueError('No reliable center depth')
        q=torch.quantile(z[valid][::2],tensor([.55,.82]))
        self.distance=float(q[1])
        # Remove near subjects and a narrow guard band, including uncertain silhouettes.
        near=(valid & (z<q[0])).float()
        guard=F.max_pool2d(near[None,None],9,1,4)[0,0]
        mask=valid & (guard==0)
        self.donors=float(mask.float().mean())
        wt=mask.float()[...,None]
        color=srgb_to_linear_t((b/a[...,None].clamp_min(.01)).clamp(0,1))
        packed=torch.cat([color*wt,wt],2).permute(2,0,1)[None]
        packed=F.pad(packed,(pad,)*4)
        H,W=packed.shape[-2:]
        # Normalized low-pass extension, no reflection or history feedback.
        result=torch.zeros_like(packed[:,:3])
        remaining=torch.ones_like(packed[:,3:])
        for radius in [4,12,32,64,128]:
            small=F.avg_pool2d(packed,radius,radius,ceil_mode=True)
            for _ in range(2):
                small=F.avg_pool2d(small,3,1,1)
            up=F.interpolate(small,scale_factor=radius,mode='bilinear',align_corners=False)[:,:,:H,:W]
            mass=up[:,3:]
            weight=remaining*smooth(mass/.22)
            result+=weight*up[:,:3]/mass.clamp_min(1e-6)
            remaining-=weight
        confidence=1-remaining
        result=linear_to_srgb_t((result/confidence.clamp_min(1e-6)).clamp(0,1))
        self.tex=torch.cat([result,confidence],1)
        y,x=torch.meshgrid(torch.arange(h,device=DEVICE),torch.arange(w,device=DEVICE),indexing='ij')
        self.x=(2*(x+.5)/w-1)
        self.y=(1-2*(y+.5)/h)
        edge=torch.minimum(torch.minimum(x,w-1-x),torch.minimum(y,h-1-y))
        self.edge=edge

    def project(self,pose):
        # Intersect each output ray with the same plane in initial camera coordinates.
        h,w=self.shape
        p,r,u,f=camera_basis_t(pose)
        o,R,U,N=self.basis
        tx,ty=view_tans(w,h,pose['fov'],self.hf)
        def ray(axis):
            return (r@axis)*tx*self.x+(u@axis)*ty*self.y+f@axis
        denom=ray(N)
        z=(self.distance-(p-o)@N)/denom.clamp_min(1e-6)
        i=((p-o)@R+z*ray(R))/(self.distance*self.tx)
        j=-((p-o)@U+z*ray(U))/(self.distance*self.ty)
        x=i*w/(w+2*self.pad)
        y=j*h/(h+2*self.pad)
        grid=torch.stack((x,y),2)
        layer=F.grid_sample(self.tex,grid[None],align_corners=False)[0].permute(1,2,0)
        outside=torch.maximum((i.abs()-1)*w/2,(j.abs()-1)*h/2)
        fade=smooth(1-outside/self.pad)
        confidence=layer[...,3]*fade*(denom>0)*(z>0)
        return layer[...,:3],confidence,z

    @torch.no_grad()
    def render(self,pose,images):
        p0,blk,mag=images
        b=rgb(blk)
        t=trans(b,rgb(mag))
        layer,c,z=self.project(pose)
        # Keep reliable pixels bit-exact. Fade in only where the default clear color leaks.
        mix=smooth((t-.15)/.32)*c
        out=torch.lerp(rgb(p0),(b+t[...,None]*layer).clamp(0,1),mix[...,None])
        return (out*255+.5).byte().cpu().numpy(),mix.cpu().numpy(),z.cpu().numpy()
