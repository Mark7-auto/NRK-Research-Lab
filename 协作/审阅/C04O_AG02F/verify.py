from pathlib import Path
import sys,hashlib,json
from PIL import Image
a,b,d=map(Path,sys.argv[1:])
def check(p,h):assert hashlib.sha256(p.read_bytes()).hexdigest()==h,p
lines=(b/'SHA256SUMS.txt').read_text().splitlines()
for l in lines:
 h,p=l.split('  ',1);check(b/p,h)
f=json.loads((a/'outputs/frozen_manifest.json').read_text())
check(a/'frozen_eval_config.json',f['config_sha256'])
for p,h in f['input_hashes'].items():
 k,v=p.split('/');check(b.parent/k/'data'/v,h)
print(len(lines),len(f['input_hashes']))
for j,p in enumerate([b/'figures/4_adaptive_16_door_zoom.png',b/'figures/4_adaptive_48_nro.png',b/'figures/17_2_nro.png',a/'figures/4_tail86_diag_failure_fg_excl_overlay.png',a/'outputs/mn_eval/figures/4_wood_frame_MvsN_fg_excl_overlay.png']):
 im=Image.open(p); im.thumbnail((780,340));im.save(d/f'{j}.png')
