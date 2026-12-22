from pathlib import Path
import sys,numpy as np,json
from PIL import Image
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'C04D'))
import plane
from c04c_common import SAMPLES,parse_ply_vertices_and_meta,verify_input_ply_hashes
def clean():
    verify_input_ply_hashes()
    path=SAMPLES['test_10_portrait']['ply']
    v,m=parse_ply_vertices_and_meta(path)
    src=Image.open(ROOT.parents[1]/'ML-SHARP/test-library/images/10_portrait_by_car.jpg')
    assert list(src.size)==m['image_size']
    w,h=src.size
    fx=m['intrinsic'][0]
    z=v['z']
    u=w/2+fx*v['x']/z
    t=h/2+fx*v['y']/z
    x=(u/4).astype(int).clip(0,w//4-1)
    y=(t/4).astype(int).clip(0,h//4-1)
    ref=np.array(src.resize((w//4,h//4),Image.Resampling.BOX))[y,x]/255.
    col=np.stack([v['f_dc_'+str(k)]*.28209479+.5 for k in range(3)],1)
    # Check for a separate, opaque surface agreeing with the original source photo.
    err=np.abs(col-ref).mean(1)
    ok=(err<.085)&(v['opacity']>1.)&(z>0)
    cell=(t//32).astype(int)*(w//32)+(u//32).astype(int)
    cells,ind=np.unique(cell,return_inverse=True)
    count=np.bincount(ind,weights=ok)
    avg=np.bincount(ind,weights=z*ok)/count.clip(1)
    delta=(avg[ind]-z)/z
    # Pilot restricted to the foreground arm, specified in original image coordinates.
    roi=(u>2280)&(u<2850)&(t>2180)&(t<3360)
    pick=roi & (count[ind]>=4)&(delta>.002)&(delta<.15)&(col[:,0]<.29)&(ref[:,0]-col[:,0]>.19)&(ref[:,0]-ref[:,2]>.08)
    # Include neighboring dark outliers projected just beyond the silhouette:
    # require proximity to confirmed errors and significant depth separation.
    from PIL import ImageFilter
    support=np.zeros((h//4,w//4),np.uint8)
    support[y[pick],x[pick]]=1
    close=np.asarray(Image.fromarray(support).filter(ImageFilter.MaxFilter(27)))[y,x]>0
    pick |= roi & close & (count[ind]>=4) & (delta>.023) & (delta<.15) & (col[:,0]<.20)
    print('eligible' ,pick.sum(),np.percentile(err[roi],[25,50,80]))
    v['opacity'][pick]=-18.
    raw=path.read_bytes()
    start=raw.index(b'\n',raw.index(b'end_header'))+1
    (ROOT/'data/portrait.ply').write_bytes(raw[:start]+v.tobytes()+raw[start+v.nbytes:])
    np.savez(ROOT/'data/changes.npz',idx=np.where(pick)[0],source_x=u[pick],source_y=t[pick],delta=delta[pick])
if __name__=='__main__': clean()

