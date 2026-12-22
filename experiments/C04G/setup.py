from common import *
depths={}
for k in samples:
    v,m,ref,z,x,y,c=inputs(k)
    depths[k]=float(np.percentile(z,25))
    print(k,ref.size,depths[k],flush=True)
(ROOT/'data/depths.json').write_text(json.dumps(depths))
