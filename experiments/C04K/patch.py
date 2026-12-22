"""Run an independent, deterministic within-layer texture ablation on train views."""
from stereo import *
from score import strip
from PIL import Image
def match(im,valid,known,hole,rng):
    # Masked PatchMatch. Offsets are propagated in alternating directions;
    # random search radius decreases geometrically. No source may overlap the hole.
    size=11;r=size//2
    candidates=np.argwhere(ndi.minimum_filter((valid&known).astype('uint8'),size=size,mode='constant'))
    if len(candidates)<20:return None
    target=np.argwhere(hole)
    a=im.astype(np.float32)
    shifts=np.zeros((*im.shape[:2],2),int)
    ok_src=np.zeros_like(hole);ok_src[tuple(candidates.T)]=1
    for y,x in target:shifts[y,x]=candidates[rng.integers(len(candidates))]-[y,x]
    for it in range(4):
        d=1 if it%2==0 else -1
        for y,x in target[::d]:
            vec=[shifts[y,x]]
            for dy,dx in [(-d,0),(0,-d)]:
                if hole[y+dy,x+dx]:vec.append(shifts[y+dy,x+dx])
            for radius in (48,24,12,6,3,1):
                vec.extend(shifts[y,x]+rng.integers(-radius,radius+1,(3,2)))
            vec.extend(candidates[rng.integers(len(candidates),size=8)]-[y,x])
            pts=np.asarray(vec)+[y,x]
            pts=pts[(pts[:,0]>=0)&(pts[:,0]<len(a))&(pts[:,1]>=0)&(pts[:,1]<a.shape[1])]
            pts=pts[ok_src[tuple(pts.T)]]
            y0,x0=np.where((known&valid)[y-r:y+r+1,x-r:x+r+1])
            yy,xx=y0-r,x0-r
            e=a[pts[:,0,None]+yy,pts[:,1,None]+xx]-a[y+yy,x+xx]
            shifts[y,x]=pts[np.argmin((e*e).mean((1,2)))]-[y,x]
    out=im.copy()
    for y,x in target:
        offsets=shifts[y-2:y+3,x-2:x+3][hole[y-2:y+3,x-2:x+3]]
        out[y,x]=np.median(a[y+offsets[:,0],x+offsets[:,1]],0)
    return out
def run():
    rng=np.random.default_rng(123)
    stats=[];panels=[]
    for i in json.loads(Path('alignment.json').read_text())['ids']:
        im=cv2.resize(cv2.imread(f'train/{i:02}.png'),(400,268),interpolation=cv2.INTER_AREA)
        layer=np.load(f'official/{i}.npz')
        z=layer['z'].copy();z[layer['mask']>0]=0
        lo=ndi.minimum_filter(z,17);hi=ndi.maximum_filter(z,17)
        ys,xs=np.where((lo>0)&(hi<1.06*lo))
        if not len(xs):continue
        test=[]
        for t in rng.permutation(len(xs))[:150]:
            y,x=ys[t],xs[t]
            if min(y,x,268-y,400-x)<38:continue
            sel=np.s_[y-36:y+37,x-36:x+37]
            tile=im[sel].copy();dep=z[sel]
            valid=(dep>z[y,x]*.94)&(dep<z[y,x]*1.06)
            valid=ndi.label(valid)[0];valid=valid==valid[36,36]
            hole=np.zeros_like(valid);hole[34:39,34:39]=True
            # Select textured surroundings without reading the masked RGB.
            visible=tile[27:46,27:46][~hole[27:46,27:46]]
            if visible.mean(1).std()<12:continue
            corrupted=tile.copy();corrupted[hole]=0
            pred=match(corrupted,valid,~hole,hole,rng)
            if pred is None:continue
            tele,ns=[cv2.inpaint(corrupted,hole.astype('uint8'),2,mode) for mode in (cv2.INPAINT_TELEA,cv2.INPAINT_NS)]
            results=[tele,ns,pred]
            for a in results:assert np.array_equal(a[~hole],tile[~hole])
            e=[float(abs(a.astype(float)-tile)[hole].mean()) for a in results]
            stats.append([i,int(x),int(y),*e])
            if len(panels)<5:
                panels.append(strip([ (name,cv2.resize(a[19:54,10:62],(400,268),interpolation=cv2.INTER_NEAREST)) for name,a in zip(['原片','挖孔','Telea','NS','PatchMatch'],[tile,corrupted,*results])]))
            break
    if panels:Image.fromarray(np.vstack(panels)).save('results/patch.png')
    Path('results/patch.json').write_text(json.dumps(stats,indent=2))
    if stats:print(len(stats),np.mean(np.array(stats)[:,3:],axis=0))
if __name__=='__main__':run()

