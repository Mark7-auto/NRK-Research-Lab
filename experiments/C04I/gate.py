import numpy as np,json
from pathlib import Path
out={}
for k,m in [(14,38),(4,45),(10,42),(17,37)]:
    a=np.load(f'data/{k}.npy',mmap_mode='r')[m].astype(float)/255
    pred=np.load(f'data/{k}_hold.npy')
    out[k]=[]
    for side in (0,1):
        orig=a[:,::-1] if side else a
        baseline=orig[:,16:20].mean(1,keepdims=True)
        p=pred[side]
        def score(s):
            mask=p[:,s,3]>.45
            return [int(mask.sum())]+[round(float(np.abs((x-orig[:,:16])[:,s][mask]).mean()*255),3) if mask.any() else None for x in (baseline,p[:,:,:3])]
        train=score(slice(8,16))
        test=score(slice(8))
        use=train[0]>=800 and train[2]<min(train[1]*.85,10)
        out[k].append(dict(select=train,check=test,enable=use))
        print(k,side,train,test,use)
Path('data/gates.json').write_text(json.dumps(out,indent=2))

