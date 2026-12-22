import json,sys
from pathlib import Path
from PIL import Image
import numpy as np
root=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[1]
def read(tag,k):
    return np.asarray(Image.open(root/('renders' if k=='p0' else 'masks')/(tag+'__'+k+'.png')).convert('RGB'),dtype=np.int16)
def audit(tags):
    prev=None
    rows=[]
    for tag in tags:
        a,b,m=[read(tag,k)[::3,::3].copy() for k in ('p0','blk','mag')]
        ok=(m-b)[:,:,0]<=1
        if prev is not None:
            mask=ok & prior
            rows.append([np.abs(a-b)[mask].mean(),np.abs(a-prev)[mask].mean()])
        prev,prior=b,ok
    return np.array(rows)
if __name__=='__main__':
    d=json.loads((root/'data/c04c_capture_manifest.json').read_text(encoding='utf8'))
    failed=False
    for name,s in d['sequences'].items():
        tags=[f['tag'] for f in s['frames']]
        v=audit(tags)
        rt=[float(np.abs(read(tags[0],k)-read(tags[-1],k)).mean()) for k in ('p0','blk','mag')]
        print(name,'current,previous',v.mean(0),'max current',v[:,0].max(),'roundtrip',rt)
        failed |= not (v[:,0].max()<0.1 and max(rt)<0.1 and v[:,1].mean()>1)
    sys.exit(int(failed))
