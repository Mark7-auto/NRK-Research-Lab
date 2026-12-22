from pathlib import Path
import sys
H=Path(__file__).resolve().parent
sys.path.insert(0,str(H.parent/'C04G'))
from combine import *
from surface import box,expand
from plane import tensor

def avg(c,r):
    return F.avg_pool2d(c.permute(2,0,1)[None],2*r+1,1,r,count_include_pad=False)[0].permute(1,2,0)
def byte(c):
    return (c.clamp(0,1)*255+.5).byte().cpu().numpy()

def antialias(c):
    # Structure tensor gives the normal to a coherent contour.
    l=c@c.new_tensor([.299,.587,.114])
    def diff(a,i):return a.roll(-1,i)-a.roll(1,i)
    x,y=diff(l,1),diff(l,0)
    a,b,d=box(x*x,2),box(x*y,2),box(y*y,2)
    strength=(a+d).sqrt()
    coherence=((a-d)**2+4*b*b).sqrt()/(a+d+.0001)
    angle=.5*torch.atan2(2*b,a-d)
    h,w=l.shape
    yy,xx=torch.meshgrid(torch.arange(h,device=l.device),torch.arange(w,device=l.device),indexing='ij')
    def at(s):
        grid=torch.stack([(xx+.5-s*angle.sin())*2/w-1,(yy+.5+s*angle.cos())*2/h-1],2)
        return F.grid_sample(c.permute(2,0,1)[None],grid[None],align_corners=False,padding_mode='border')[0].permute(1,2,0)
    target=(at(1.3)+at(-1.3)+at(.65)+at(-.65))/4
    # Limit visible change in dark fabric and isolated thin strands.
    gain=smooth((strength-.045)/.115)*smooth((coherence-.24)/.54)
    gain[:3]=0;gain[-3:]=0;gain[:,:3]=0;gain[:,-3:]=0
    cap=.015+.073*smooth((l-.27)/.20)
    delta=target-c
    return c+delta*(gain*.86*torch.minimum(cap/delta.abs().amax(2).clamp_min(.001),torch.ones_like(l)))[...,None]

class Patch(Surface):
    def paint(self,p,frame):
        dx,dy=[self.f*p['position'][axis] for axis in 'xy']
        x,y=self.x,self.y
        i=(x+dx*self.inv).round().long().clamp(0,self.w-1)
        j=(y+dy*self.inv).round().long().clamp(0,self.h-1)
        buf=torch.zeros_like(x)
        buf.flatten().scatter_reduce_(0,(j*self.w+i).flatten(),(self.inv*(self.weight>.01)).flatten(),reduce='amax')
        inv=torch.where(buf>0,buf,expand(buf,2))
        u,v=x-dx*inv,y-dy*inv
        grid=torch.stack([(u+.5)*2/self.w-1,(v+.5)*2/self.h-1],2)
        src=torch.cat([self.soft,self.weight[...,None],self.inv[...,None]],2)
        hit=F.grid_sample(src.permute(2,0,1)[None],grid[None],align_corners=False)[0].permute(1,2,0)
        err=abs(inv-hit[...,4])*np.hypot(dx,dy)
        wt=hit[...,3]*(inv>0)*(1-smooth((err-.85)/1.8))
        return byte(torch.lerp(rgb(frame),hit[:,:,:3],wt[...,None]))

def repair(layer,p,im,prev):
    t=trans(rgb(im[1]),rgb(im[2]))
    tex,confidence,_=layer.project(p)
    # Continuous footprint instead of per-dot opacity. Reject isolated interior holes.
    local=box(t,5)
    large=box(box(t,12),12)
    rim=smooth((large-.005)/.12)
    holes=smooth((local-.02)/.24)
    # Source pixels that have a solid neighborhood. Estimate a fallback using
    # normalized multiscale filtering; no texture replication along scanlines.
    solid=smooth((.07-local)/.065)*smooth((.04-t)/.04)
    color=rgb(im[0])
    pack=torch.cat([color*solid[...,None],solid[...,None]],2).permute(2,0,1)[None]
    base=tex
    support=confidence
    for r in (128,64,32,12,5):
        small=F.avg_pool2d(pack,r,r,ceil_mode=True)
        for _ in range(2):small=F.avg_pool2d(small,3,1,1,count_include_pad=False)
        bank=F.interpolate(small,scale_factor=r,mode='bilinear',align_corners=False)[0].permute(1,2,0)[:t.shape[0],:t.shape[1]]
        m=bank[...,3]
        available=smooth(m/(.042 if r>=64 else .30))
        support=torch.maximum(support,available)
        weight=available*(1-.18*confidence*(1-smooth(large/.55)))
        base=torch.lerp(base,bank[...,:3]/m.clamp_min(.001)[...,None],weight[...,None])
    # Use full alpha over a stable plane before suppressing stray partial splats.
    filled=(rgb(im[1])+t[...,None]*base).clamp(0,1)
    softened=avg(filled,3)
    mix=torch.maximum(rim,holes*.72)
    restore=torch.lerp(filled,softened,(mix*.85)[...,None])
    restore=torch.lerp(restore,base,(smooth((large-.015)/.21))[...,None])
    # Hold coherent opaque structures, especially where a moving subject meets the rim.
    keep=smooth((.04-t)/.04)*smooth((.012-box(t,2))/.011)
    mask=torch.maximum(mix,smooth(t/.18))*(1-keep)*smooth(support/.36)
    out=torch.lerp(rgb(prev),restore,mask[...,None])
    return byte(out),byte(antialias(out)),mask.cpu().numpy()

