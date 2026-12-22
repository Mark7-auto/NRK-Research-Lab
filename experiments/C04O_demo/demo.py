from pathlib import Path
import sys,json,subprocess,cv2
from PIL import Image,ImageDraw,ImageFont
import numpy as np
D=Path(__file__).resolve().parent
E=D.parent
sys.path.insert(0,str(E/'C04N'))
import project_n as pn
ff=E.parent/'tools/ffmpeg-win-x86_64-v7.1.exe'
def enc(name,w,h):
 return subprocess.Popen([str(ff),'-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}','-r','16','-i','-','-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p','-crf','13','-movflags','+faststart',str(D/f'videos/{name}.mp4')],stdin=subprocess.PIPE)
def read(tag):
 root=pn.C04I_DIR if tag.startswith('14_') else D
 return tuple(np.array(Image.open(root/f/(tag+'__'+s+'.png')).convert('RGB')) for f,s in [('renders','p0'),('masks','blk'),('masks','mag')])
pn.j_baseline.read=read
labels=['耳机   ±6°','台灯   ±5°','窗外建筑   ±3°']
def panel(frames,titles):
 w,h=frames[0].shape[1],frames[0].shape[0]
 im=Image.new('RGB',(len(frames)*(w+6)-6,h+56),'#101923')
 dr=ImageDraw.Draw(im)
 for i,(arr,title) in enumerate(zip(frames,titles)):
  x=i*(w+6)
  dr.text((x+16,27),title,font=font,fill='#f3f5fa',anchor='lm')
  im.paste(Image.fromarray(arr),(x,56))
 return im
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',24)
allframes=[];best=[];metrics={}
for ki,k in enumerate(['14','17','10']):
 series=pn.get_rows(k) if k=='14' else [r for r in json.loads((D/'data/poses.json').read_text())['captures'] if r['group']==k]
 assert len(series)==49
 p=pn.IsolatedProjector(k)
 n,o=[p.load_atlas(E/f'C04{t}/data/{k}_{t}.npz') for t in 'NO']
 frames=[];peak=-1;stats=[]
 for j,r in enumerate(series):
  a,b,w,_=p.render(r,n)
  _,c,v,_=p.render(r,o)
  if j%24==0:assert np.array_equal(a,c) and np.array_equal(b,c)
  diff=abs(c.astype('i2')-b).max(2)
  strength=cv2.boxFilter(diff.astype('f'),-1,(164,164),borderType=cv2.BORDER_CONSTANT)
  y,x=np.unravel_index(strength.argmax(),strength.shape)
  if strength[y,x]>peak:
   peak=strength[y,x];x=int(np.clip(x,82,494));y=int(np.clip(y,82,686))
   crops=[t[y-82:y+82,x-82:x+82] for t in [b,c]]
   rec=[j,x,y]
  stats.append([int((v>.25).sum()),int((diff>5).sum())])
  if j<48:frames.append((b,c))
  p._base_cache.clear()
 best.append(crops);allframes.append(frames)
 metrics[k]=dict(crop_frame_x_y=rec,counts=stats)
 print(k,rec,np.max(stats,0),flush=True)
 del p
def encode(name,seq):
 out=None
 for f in seq:
  if out is None:out=enc(name,*f.size)
  out.stdin.write(f.tobytes())
 out.stdin.close();assert out.wait()==0
for ki,k in enumerate(['14','17','10']):
 encode(k,(Image.fromarray(f[1]) for f in allframes[ki]))
encode('orbit',(panel([s[j][1] for s in allframes],labels) for j in list(range(48))*2))
encode('compare',(panel(pair,[labels[i]+'   /   旧版 N', '新版 O']) for i,s in enumerate(allframes) for pair in s))
panel([s[12][1] for s in allframes],labels).resize((1044,494)).save(D/'figures/preview.png')
grid=panel([np.vstack([cv2.resize(x[j],(328,328)) for x in best]) for j in range(2)],['旧版 N','新版 O'])
grid.save(D/'figures/detail.png')
for v in (D/'videos').glob('*.mp4'):
 raw=subprocess.check_output([str(ff),'-v','error','-xerror','-i',str(v),'-vf','scale=72:96','-pix_fmt','rgb24','-f','rawvideo','-'])
 assert len(raw)==72*96*3*dict(orbit=96,compare=144).get(v.stem,48)
(D/'data/check.json').write_text(json.dumps(metrics))
print('PASS')
