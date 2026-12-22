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
    for r in rows[4:17]:
        a,j,b,_,wt=proc(r)
        pos,right,up,front=[v.cpu().numpy() for v in camera_basis_t(r['pose'])]
        p=X-pos
        u=287.5+f0*(p@right)/(p@front)
        v=383.5-f0*(p@up)/(p@front)
        def sample(im):return cv2.remap(im,u.astype('f')[:,None],v.astype('f')[:,None],cv2.INTER_LINEAR)[:,0]
        out=np.stack([sample(im) for im in [j,b]],axis=1).astype(float)
        out[sample(wt)<.93]=np.nan
        tracks.append(out)
    t=np.stack(tracks)
    keep=np.isfinite(t[:,:,0,0]).sum(0)>=6
    assert keep.any()
    std=np.nanstd(t[:,keep],axis=0).mean(-1)
    report=dict(reliable=int(keep.sum()),mean_std=std.mean(0).tolist(),p90_std=np.percentile(std,90,axis=0).tolist())
    print(report)
    (L/'data/tracks.json').write_text(json.dumps(report))
    rows2=[]
    for n in ['adaptive','8','10']:
        data=np.load(L/f'data/{n}_16.npz')
        rows2.append(np.array(strip([data[k][72:340,370:530] for k in ['old','new']],['C04J','C04L'])))
    Image.fromarray(np.hstack(rows2)).save(L/'figures/range.png')
if __name__=='__main__':verify()
