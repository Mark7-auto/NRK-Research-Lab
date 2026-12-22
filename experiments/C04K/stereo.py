from pathlib import Path
import numpy as np,cv2,torch,json
import torch.nn.functional as F
from scipy import ndimage as ndi
cv2.setNumThreads(3)
device='cuda'
def T(a):return torch.as_tensor(a,dtype=torch.float32,device=device)
def smooth(a,n=7):return F.avg_pool2d(a,n,1,n//2,count_include_pad=False)
class Cameras:
    def __init__(self,mode,w=400,h=268):
        self.mode=mode
        self.ids=json.loads(Path('alignment.json').read_text())['ids']
        self.hold=json.loads(Path('split.json').read_text())['hold']
        data=np.load(mode+'.npz')
        self.C=T(data['C']);self.R=T(data['R'])
        self.w,self.h=w,h
        K=[]
        for i in range(26):
            hh,ww=cv2.imread(f'train/{i:02}.png',0).shape if i in self.ids else (0,0)
            if i not in self.ids:
                from poses import calibration
                _,origW,origH,*_=calibration()[i]
                hh,ww=round(1600*origH/origW),1600
            K.append(np.diag([w/ww,h/hh,1])@data['K'][i])
        self.K=T(np.stack(K))
        y,x=torch.meshgrid(torch.arange(h,device=device),torch.arange(w,device=device),indexing='ij')
        self.pix=torch.stack([x+.5,y+.5,torch.ones_like(x)],-1)
        self.ray=self.pix.reshape(-1,3)@torch.linalg.inv(self.K).transpose(1,2)@self.R
        self.color={i:cv2.resize(cv2.imread(f'train/{i:02}.png'),(w,h),interpolation=cv2.INTER_AREA) for i in self.ids}
        self.gray={i:T(cv2.cvtColor(v,cv2.COLOR_BGR2GRAY))/255 for i,v in self.color.items()}
        self.P=self.K@self.R
        self.neighbors={}
        for i in self.ids+self.hold:
            r=self.ray[i,::151]
            pts=r[None]*T([1.,2.,4.,7.])[:,None,None]+self.C[i]
            q=(pts.reshape(-1,3)[None]-self.C[:,None])@self.P.transpose(1,2)
            xy=q[:,:,:2]/q[:,:,2:]
            support=((q[:,:,2]>0)&(xy>0).all(2)&(xy<T([w,h])).all(2)).float().mean(1)
            baseline=(self.C-self.C[i]).norm(dim=1)
            score=support*torch.exp(-baseline*.35)*torch.clamp(baseline/.15,max=1)
            self.neighbors[i]=[j for j in score.argsort(descending=True).tolist() if j in self.ids and j!=i][:6]
    def warp(self,i,j,z):
        q=(self.ray[i]@self.P[j].T).reshape(1,self.h,self.w,3)*z[...,None]+self.P[j]@(self.C[i]-self.C[j])
        return q[...,:2]/q[...,2:].clamp_min(1e-5)*T([2/self.w,2/self.h])-1,q[...,2]
    def depth(self,i):
        a=self.gray[i][None,None]
        mu=smooth(a)
        var=(smooth(a*a)-mu*mu).clamp_min(0)
        planes=1/torch.linspace(1/14,1/.42,192,device=device)
        volumes=[]
        for z in planes.split(24):
            costs=[]
            for j in self.neighbors[i]:
                grid,dep=self.warp(i,j,z[:,None,None])
                b=F.grid_sample(self.gray[j][None,None].expand(len(z),1,-1,-1),grid,align_corners=False)
                mb=smooth(b)
                vb=(smooth(b*b)-mb*mb).clamp_min(0)
                corr=(smooth(a*b)-mu*mb)/torch.sqrt((var+.00008)*(vb+.00008))
                cost=(1-corr).clamp_min(0)+1.8*smooth((a-b).abs().clamp_max(.15),5)
                costs.append(cost[:,0].masked_fill((grid.abs().amax(3)>.985)|(dep<.1),2.5))
            v=torch.stack(costs).topk(2,dim=0,largest=False).values.mean(0)
            volumes.append(smooth(v[:,None],3)[:,0])
        cost=torch.cat(volumes)
        score,k=cost.min(0)
        depths=planes[k]
        valid=(score<.62)&(k>0)&(k<len(planes)-1)&(var[0,0]>.00009)
        return depths*valid
    def consistent(self,i,maps):
        z=maps[i]
        votes=torch.zeros_like(z)
        for j in self.neighbors[i]:
            grid,d=self.warp(i,j,z[None])
            repro=F.grid_sample(maps[j][None,None],grid,mode='nearest',align_corners=False)[0,0]
            votes+=((repro-d[0]).abs()<.035*d[0])&(repro>0)
        return (z*(votes>=1)).cpu().numpy()
def fill(z,im):
    # Accept only enclosed small gaps with continuous boundary depths.
    out=z.copy(); color=im.copy()
    labels,n=ndi.label(z==0)
    mask=np.zeros_like(z,np.uint8)
    for idx,(sy,sx) in enumerate(ndi.find_objects(labels),1):
        if sx.stop-sx.start>10 or sy.stop-sy.start>10:continue
        if min(sy.start,sx.start,z.shape[0]-sy.stop,z.shape[1]-sx.stop)<4:continue
        box=np.s_[sy.start-4:sy.stop+4,sx.start-4:sx.stop+4]
        hole=labels[box]==idx
        if hole.sum()>32:continue
        ring=ndi.binary_dilation(hole,iterations=2)&~hole
        depth=z[box][ring]
        if depth.min()<=0 or depth.max()>depth.min()*1.035:continue
        med=np.median(depth)
        # RGB at valid measured depth is immutable. Compare Telea with actual training color.
        mask[box][hole]=1
        out[box][hole]=med
    if mask.any():color=cv2.inpaint(im,mask,1.5,cv2.INPAINT_TELEA)
    assert np.array_equal(im[z>0],color[z>0])
    return out,color,mask
if __name__=='__main__':
    for mode in ('official','estimated'):
        cam=Cameras(mode)
        dest=Path(mode);dest.mkdir(exist_ok=True)
        (dest/'neighbors.json').write_text(json.dumps(cam.neighbors))
        cam.neighbors={int(k):v for k,v in json.loads(Path('official/neighbors.json').read_text()).items()}
        maps={i:cam.depth(i) for i in cam.ids}
        for i in cam.ids:
            d=cam.consistent(i,maps)
            z,c,m=fill(d,cam.color[i])
            print(mode,i,round(float((d>0).mean()),3),int(m.sum()),flush=True)
            np.savez(dest/f'{i}.npz',z=z,color=c,mask=m)
