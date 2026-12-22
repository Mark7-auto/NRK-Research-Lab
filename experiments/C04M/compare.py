from pathlib import Path
import sys
M=Path(__file__).resolve().parent
sys.path.insert(0,str(M.parent/'C04L'))
from layer import *
import subprocess
def verify():
    for v in (L/'videos').glob('*.mp4'):
        out=subprocess.check_output([ff,'-v','error','-xerror','-i',str(v),'-vf','scale=72:96','-f','rawvideo','-pix_fmt','rgb24','-'])
        assert len(out)==72*96*3*64
    assert len(list((L/'videos').glob('*.mp4')))==8
    # Sample lossless renders at the same 3D locations in moving views.
    atlas=np.load(L/'data/atlas.npz')
    z=np.load('data/z.npy')
    valid=(z>0)&(z<2.35)&(atlas['source']==2)
    y,x=np.nonzero(valid)
    f0=384/np.tan(np.radians(59.96/2))
    X=np.column_stack([(287.5-x)/f0,(383.5-y)/f0,np.ones(len(y))])*5.85
    proc=camera()
    tracks=[]
    for idx,r in enumerate(rows[4:17],4):
        a,j,b,_,wt=proc(r)
        pos,right,up,front=[v.cpu().numpy() for v in camera_basis_t(r['pose'])]
        p=X-pos
        u=287.5+f0*(p@right)/(p@front)
        v=383.5-f0*(p@up)/(p@front)
        def sample(im):return cv2.remap(im,u.astype('f')[:,None],v.astype('f')[:,None],cv2.INTER_LINEAR)[:,0]
        out=np.stack([sample(im) for im in [j,b,np.load(M/f"data/track{idx}.npy")]],axis=1).astype(float)
        out[sample(wt)<.93]=np.nan
        tracks.append(out)
    t=np.stack(tracks)
    keep=np.isfinite(t[:,:,0,0]).sum(0)>=6
    assert keep.any()
    std=np.nanstd(t[:,keep],axis=0).mean(-1)
    report=dict(reliable=int(keep.sum()),mean_std=std.mean(0).tolist(),p90_std=np.percentile(std,90,axis=0).tolist())
    print(report)
    (M/'data/tracks.json').write_text(json.dumps(report))

if __name__=='__main__':verify()
