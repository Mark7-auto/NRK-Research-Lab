import sys,hashlib,json
from pathlib import Path
import numpy as np
from PIL import Image,ImageFilter
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'C04C_1/scripts'))
from c04c_common import parse_ply_vertices_and_meta
lab=ROOT.parents[1]/'ML-SHARP'
samples={'10':('10_portrait_by_car','test_10_portrait'),'15':('15_studio_portrait','test_15_studio'),'02':('02_macro_pine_droplets','test_02_macro'),'06':('06_architecture_blue_sky',None)}
def files(k):
    n,p=samples[k]
    return lab/'test-library/images'/(n+'.jpg'),(lab/'outputs/dimensity'/(p+'.ply') if p else lab/'outputs/quality-compare/windows-fp32'/n/(n+'.ply'))
def inputs(k):
    img,path=files(k)
    v,m=parse_ply_vertices_and_meta(path)
    ref=Image.open(img)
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
