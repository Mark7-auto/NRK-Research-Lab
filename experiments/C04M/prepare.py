from pathlib import Path
import sys,json,cv2,numpy as np
from scipy import ndimage as ndi,signal
M=Path(__file__).resolve().parent
I=M.parent/'C04I'
J=M.parent/'C04J'
sys.path.insert(0,str(J))
from baseline import SAMPLES,PlyDepthAnisoProxy,strip
cv2.setNumThreads(4)
ids=['4','14','17','10']
index=json.loads((I/'data/verified.json').read_text())
info=json.loads((I/'data/poses.json').read_text())['captures']
def depth(k):
    SAMPLES[k]={'ply':I/f'models/I{k}.ply'}
    p=next(r['pose'] for r in info if r['group']==k)
    z=PlyDepthAnisoProxy(k).render_maps(p,576,768,False)['z_near']
    ok=(z>.05)&np.isfinite(z)
    z[~ok]=z[tuple(a[~ok] for a in ndi.distance_transform_edt(~ok,return_distances=False,return_indices=True))]
    z=cv2.medianBlur(z,5)
    np.save(f'data/z{k}.npy',z)
    return z
def peaks(z):
    a=np.log(z)
    low,high=np.percentile(a,[.2,99.8])
    edges=np.arange(low-.2,high+.23,.03)
    hist=ndi.gaussian_filter1d(np.histogram(a,edges)[0].astype(float),1.65)
    p=signal.find_peaks(hist,distance=6,prominence=hist.max()*.035)[0]
    return np.exp(edges[p]+.015)
if __name__=='__main__':
    for k in ids:
        z=depth(k)
        print(k,peaks(z),np.percentile(z,[5,25,50,75,95]))

