from pathlib import Path
import numpy as np,torch,torch.nn.functional as F,json
from PIL import Image
D='cuda'
def t(a):return torch.as_tensor(a,device=D,dtype=torch.float32)
def ramp(a):
    a=a.clamp(0,1)
    return a*a*(3-2*a)
def sample(images,x,y):
    grid=torch.stack([(x+.5)/288-1,(y+.5)/384-1],-1)
    return F.grid_sample(images.permute(0,3,1,2),grid,align_corners=False).permute(0,2,3,1)
def match(imgs,margin):
    # Dense NCC on downsampled patches, restricted to visible reference.
    a=F.avg_pool2d(imgs.mean(-1)[:,None],2)
    by,bx=torch.meshgrid(torch.arange(18,368,9,device=D),torch.arange(9+margin//2,280-margin//2,8,device=D),indexing='ij')
    pos=torch.stack([bx.flatten(),by.flatten()],1)
    pos=pos[(pos[:,0]<56+margin//2)|(pos[:,0]>232-margin//2)]
    patches=F.unfold(a,15,padding=7).transpose(1,2)
    centered=patches-patches.mean(-1,keepdim=True)
    ref=centered[0,pos[:,1]*288+pos[:,0]]
    corr=F.normalize(ref,dim=-1)@F.normalize(centered[1:],dim=-1).transpose(1,2)
    score,idx=corr.max(-1)
    back=corr.argmax(1).gather(1,idx)
    target=torch.stack([idx%288,idx//288],-1)
    ok=(score>.91)&(ref.std(-1)>.021)&((pos[back]-pos).abs().amax(-1)<3)&((target-pos).abs().amax(-1)<96)
    return pos.float()*2+.5,(target-pos).float()*2,ok
def bank(images,margin):
    pos,flow,ok=match(images,margin)
    n=len(flow)
    results=[]
    for side in [0,1]:
        # Local translation with robust consensus and bounded extrapolation.
        X=margin if not side else 575-margin
        sign=1 if not side else -1
        Y=torch.arange(0,769,8,device=D)
        dist=(pos[:,1]-Y[:,None])**2+(pos[:,0]-X)**2
        w=ok[:,None,:]*torch.exp(-dist/5400)
        v=w@flow/w.sum(2,keepdim=True).clamp_min(.001)
        for radius in (12,6,3):
            err=(flow[:,None]-v[:,:,None]).square().sum(-1)
            wt=w*torch.exp(-err/radius**2)
            mass=wt.sum(2)
            v=wt@flow/mass[...,None].clamp_min(.001)
        def up(a):return F.interpolate(a.transpose(1,2),size=769,mode='linear',align_corners=True).transpose(1,2)[:,:768]
        q=up(v)
        trust=ramp((up(mass[...,None])-1.2)/2.5)
        x=X+sign*torch.arange(-64,17,device=D)[None,None,:]
        y=torch.arange(768,device=D)[None,:,None]
        u=x+q[:,:,0:1]
        z=y+q[:,:,1:]
        data=sample(images[1:],u,z.expand_as(u))
        # Estimate gain only on inner contact band, never on a hidden pixel.
        delta=images[0,:,x[0,0,64:]]-data[:,:,64:]
        err=F.avg_pool1d(delta.abs().mean((2,3))[:,None],19,1,9,count_include_pad=False)[:,0,:,None]
        trust*=ramp((.078-err)/.052)
        trust*=ramp((q[:,:,0:1]*sign-1)/5)
        conf=trust*ramp(torch.minimum(u,575-u)/3)*ramp(torch.minimum(z,767-z)/3)
        # Compare with a second distinct donor. No fill from a single view.
        top,ids=conf.topk(2,dim=0)
        cols=data.gather(0,ids[...,None].expand(-1,-1,-1,3))
        agree=ramp((.105-(cols[0]-cols[1]).abs().mean(-1))/.073)
        weight=top[1]*agree
        color=cols[0]
        results.append(torch.cat([color,weight[...,None],ids.permute(1,2,0).float()],2))
    return torch.stack(results)
def run(k,m):
    seq=np.load(f'data/{k}.npy',mmap_mode='r')
    indices=[m]+[m+j for j in [-18,-12,-8,-5,5,8,12,18]]
    imgs=t(seq[indices])/255
    report={}
    for margin in [16,0]:
        obs=imgs.clone()
        if margin:
            obs[0,:,:margin]=0
            obs[0,:,-margin:]=0
        # Chunk correlations to fit GPU.
        b=bank(obs,margin)
        if margin:
            truth=torch.stack([imgs[0,:,:16],imgs[0].flip(1)[:,:16]])
            base=torch.stack([imgs[0,:,16:20],imgs[0].flip(1)[:,16:20]]).mean(2,keepdim=True)
            test=b[:,:,48:64]
            mask=test[...,3]>.45
            for side in (0,1):
                sel=mask[side]
                report[side]=[int(sel.sum())]+[round(float((v-truth)[side][sel].abs().mean()*255),3) if sel.any() else None for v in (base,test[...,:3])]
            np.save(f'data/{k}_hold.npy',test.cpu().numpy())
        else:
            print(k,report,'outside', (b[:,:,:64,3]>.45).sum((1,2)).tolist(),flush=True)
            np.savez(f'data/{k}_bank.npz',bank=b.cpu().numpy(),indices=indices)
    return report
if __name__=='__main__':
    r={k:run(k,m) for k,m in [(14,38),(4,45),(10,42),(17,37)]}
    Path('data/hold.json').write_text(json.dumps(r))

