"""Continuous visibility for small-baseline B03A orbits. Inputs are read only."""
from pathlib import Path
import csv, sys, subprocess, time
import numpy as np
import torch as T
import torch.nn.functional as F
ROOT=Path(r'G:\NRK-Spatial\ResearchLab')
sys.path.insert(0,str(ROOT/'prototypes/freeze-motion-preview'))
from b03a import core as B, config as C
OUT=Path(__file__).resolve().parent
DATA=C.OUTPUT_ROOT
DEV='cuda' if T.cuda.is_available() else 'cpu'
T.set_num_threads(4)
def rows():
    with open(DATA/'B03A_VIDEO_BENCHMARK.csv',encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))
def sample(k):
    return B.load_prepared_sample(k,B.load_b02_params(),B.load_b026_params())

def resolve(index,weight,depth,color,n,mode='soft',tol=.05):
    # Conditional depth: a vanishing contribution cannot abruptly own a pixel.
    def accum(v):
        return v.new_zeros((n,*v.shape[1:])).index_add_(0,index,v)
    mass=accum(weight)
    mean=accum(weight*depth)/mass.clamp_min(1e-12)
    if mode=='hard':
        near=T.full_like(mean,T.inf).scatter_reduce_(0,index,T.where(weight>1e-8,depth,T.inf),'amin')
        weight=weight*((depth-near[index])<=tol)
    elif mode=='soft':
        # Smooth suppression of occluded background, only where footprints overlap.
        excess=((mass[index]-1)*2).clamp(0,1)
        delta=((depth-mean[index])/depth.clamp_min(.05)).relu()
        weight=weight*T.exp(-40*delta*excess)
    values=accum(T.cat((color,depth[:,None],T.ones_like(depth[:,None])),1)*weight[:,None])
    return values[:,:4]/values[:,4:].clamp_min(1e-12),mass

def extend(field,mass):
    # Depth-biased normalized convolution from original donors only.
    # RGB on reliably covered pixels is left alone. No temporal history.
    confidence=(mass/.35).clamp(0,1)
    confidence=confidence.square()*(3-2*confidence)
    donor=confidence*field[...,3].clamp(1,10).pow(3)
    data=T.cat((field[...,:3]*donor[...,None],donor[...,None]),2)
    data=data.permute(2,0,1)[None]
    out=field[...,:3]*confidence[...,None]
    remain=1-confidence
    for ry,rx in [(1,2),(2,5),(4,12),(8,24)]:
        pool=F.avg_pool2d(data,(2*ry+1,2*rx+1),stride=1,padding=(ry,rx))[0].permute(1,2,0)
        a=(pool[...,3]*10).clamp(0,1)
        out=out+(remain*a)[...,None]*pool[...,:3]/pool[...,3:].clamp_min(1e-12)
        remain=remain*(1-a)
    return out, remain

class Renderer:
    def __init__(self,s):
        self.s=s
        from b025.algorithms import anchor_of
        self.tol=.05*anchor_of(s['z'],s['geom'])
        self.z=z=T.as_tensor(s['z'],device=DEV,dtype=T.float32)
        self.rgb=T.as_tensor(s['rgb_pre'],device=DEV)
        h,w=z.shape
        g=s['geom']
        y,x=T.meshgrid(T.arange(h,device=DEV),T.arange(w,device=DEV),indexing='ij')
        self.x=x.flatten()
        self.y=y.flatten()
        self.points=T.stack(((x+.5-g['cx'])*z/g['fx'],(y+.5-g['cy'])*z/g['fy'],z),2).reshape(-1,3)
        self.d=T.tensor([[0,0],[1,0],[0,1],[1,1]],device=DEV)
    def frame(self,angle,mode='soft',fill=True):
        s=self.s
        g=s['geom']
        h,w=self.z.shape
        p=B.orbit_pose_about(np.array(s['anchor']['anchor_world'],dtype=float),angle)
        # Project displacement to avoid cancellation at zero pose.
        r=T.tensor(p['R']-np.eye(3),device=DEV,dtype=T.float32)
        tr=T.tensor(np.asarray(p['C'])@p['R'],device=DEV,dtype=T.float32)
        dx,dy,dz=(self.points@r-tr).unbind(1)
        z=self.z.flatten()+dz
        u=(dx*g['fx']-(self.x+.5-g['cx'])*dz)/z
        v=(dy*g['fy']-(self.y+.5-g['cy'])*dz)/z
        x,y=u.floor(),v.floor()
        fx,fy=u-x,v-y
        xx=self.x[:,None]+x.long()[:,None]+self.d[:,0]
        yy=self.y[:,None]+y.long()[:,None]+self.d[:,1]
        valid=(xx>=0)&(xx<w)&(yy>=0)&(yy<h)&(z[:,None]>.05)
        idx=(yy*w+xx).clamp(0,h*w-1).flatten()
        a=T.stack(((1-fx)*(1-fy),fx*(1-fy),(1-fx)*fy,fx*fy),1)*valid
        field,mass=resolve(idx,a.flatten(),z.repeat_interleave(4),self.rgb.reshape(-1,3).repeat_interleave(4,0),h*w,mode,self.tol)
        field=field.view(h,w,4)
        mass=mass.view(h,w)
        rgb,rem=extend(field,mass) if fill else (field[:,:,:3],(mass<=1e-8).float())
        c=s['crop']
        sl=np.s_[c['y0']:c['y1'],c['x0']:c['x1']]
        info=T.stack([(mass[sl]<=1e-8).float().mean(),(mass[sl]<.35).float().mean(),(rem[sl]>.001).float().mean()])
        return B.to_u8(rgb[sl].cpu().numpy()),info.cpu().numpy()

def generate(folder):
    folder.mkdir()
    with open(folder/'coverage.csv','x',newline='') as f:
        log=csv.writer(f)
        log.writerow(['id','frame','angle','raw_hole','extended_region','residual','raw_frame_mae'])
        for row in rows():
            name=row['video_id']
            s=sample(row['sample_id'])
            assert B.sha256_file(s['path'])==row['input_sha256']
            r=Renderer(s)
            t=time.perf_counter()
            plan=B.make_frame_plan(float(row['theta_max_deg']))
            path=folder/(name+'.mp4')
            cmd=B.build_ffmpeg_cmd(C.FFMPEG_DEFAULT,path,s['out_w'],s['out_h'])
            cmd[1]='-n'
            last=None
            with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
                for i,p in enumerate(plan):
                    im,stats=r.frame(p['theta_deg'])
                    proc.stdin.write(im.tobytes())
                    diff=np.abs(im.astype('i2')-last).mean() if i else 0
                    log.writerow([name,i,p['theta_deg'],*stats,diff])
                    last=im
                proc.stdin.close()
                assert proc.wait()==0
            f.flush()
            print(name,round(time.perf_counter()-t,2),flush=True)
if __name__=='__main__':
    print(DEV,flush=True)
    generate(OUT/sys.argv[1])

