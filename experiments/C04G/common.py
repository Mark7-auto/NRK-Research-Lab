import sys,hashlib,json
from pathlib import Path
import numpy as np
from PIL import Image,ImageFilter
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'C04C_1/scripts'))
from c04c_common import parse_ply_vertices_and_meta
lab=ROOT.parents[1]/'ML-SHARP'
from PIL import ImageOps
samples={'10':'test_10_portrait','15':'test_15_studio',**json.loads((ROOT/'sources.json').read_text())}
def files(k):
    if k in ('10','15'):
        return next((lab/'test-library/images').glob(k+'_*.jpg')),lab/'outputs/dimensity'/(samples[k]+'.ply')
    return ROOT/samples[k],ROOT/'models'/(k+'.ply')
def inputs(k):
    img,path=files(k)
    v,m=parse_ply_vertices_and_meta(path)
    ref=ImageOps.exif_transpose(Image.open(img)).convert("RGB")
    w,h=ref.size
    assert [w,h]==m['image_size']
    z=v['z']
    x=m['intrinsic'][2]+m['intrinsic'][0]*v['x']/z
    y=m['intrinsic'][5]+m['intrinsic'][4]*v['y']/z
    c=np.stack([v['f_dc_'+str(i)]*.28209479+.5 for i in range(3)],1)
    return v,m,ref,z,x,y,c
if __name__=='__main__':
    for k in samples:
        v,m,ref,z,x,y,c=inputs(k)
        w,h=ref.size
        src=np.asarray(ref.resize((768,768),Image.Resampling.BOX))[np.clip((y*768/h).astype(int),0,767),np.clip((x*768/w).astype(int),0,767)]/255.
        print(k,ref.size,m['fov_y_deg'],np.percentile(abs(c-src).mean(1),[25,50,75,90]),np.percentile(z,[5,50,95]))
