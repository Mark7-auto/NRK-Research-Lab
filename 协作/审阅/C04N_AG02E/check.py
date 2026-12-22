from pathlib import Path
import numpy as np,hashlib,json,sys
b=Path('experiments/C04N')
a=Path(sys.argv[1])
def check(p,h):assert hashlib.sha256(p.read_bytes()).hexdigest()==h,p
lines=(b/'SHA256SUMS.txt').read_text().splitlines()
for l in lines:
 h,p=l.split('  ',1);check(b/p,h)
f=json.loads((a/'outputs/frozen_manifest.json').read_text())
check(a/'frozen_eval_config.json',f['config_sha256'])
for p,h in f['input_hashes'].items():
 k,v=p.split('/');check(b.parent/k/'data'/v,h)
print(len(lines),len(f['input_hashes']))
for k,end in [(4,80),(14,67),(17,65),(10,75)]:
 for t in 'MN':
  v=np.load(b/f'data/{k}_{t}.npz')
  for key in ['donor_frames','source_frame']:
   if key in v:
    ix=np.unique(v[key]); print(k,t,key,ix)
    assert all(9<=j<=end for j in ix if j>=0)
  print((v['wt']>.25).sum())
