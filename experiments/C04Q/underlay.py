from pathlib import Path
import numpy as np,cv2,json,sys
def img(k,j):
 return cv2.imread(f'renders/{k}_{j}__p0.png')
def miss(k,j):
 def read(bg):return cv2.imread(f'masks/{k}_{j}__{bg}.png')[:,:,0].astype('f')
 return np.maximum(0,read('mag')-read('blk'))/255
def blur(x,n):return cv2.GaussianBlur(x,(0,0),n)
def build(k,z0):
 p=Path('G:/NRK-Backups/HEIC-OPPO-20261217/portrait.ply') if k=='river' else Path('../C04I/models/I%d.ply'%dict(building=10,person=4,lamp=17)[k])
 data=p.read_bytes();i=data.index(b'end_header')+len(b'end_header')
 i=data.index(b'\n',i)+1
 n=1179648
 a=np.frombuffer(data,'<f4',n*14,i).reshape(2,768,768,14)
 z=a[0,:,:,2]
 fx=np.frombuffer(data,'<f4',25,i+n*56)[16]
 h=np.frombuffer(data,'<u4',2,i+n*56+100)[1]
 f=fx*768/h
 c=img(k,0)
 rgb=cv2.resize(c[:,:,::-1].astype('f')/255,(768,768))
 # Back-project risk from the long push at each source depth, no semantic labels.
 d=z-z0*.58
 u=(287.5+f*a[0,:,:,0]/d.clip(.001)).astype('f')
 v=(383.5+f*a[0,:,:,1]/d.clip(.001)).astype('f')
 holes=miss(k,2)
 risk=blur(cv2.dilate((holes>.25).astype('f'),np.ones((11,11),'uint8')),6)
 support=cv2.remap(risk,u,v,cv2.INTER_LINEAR)
 inv=z0/z.clip(.0001)
 avg=blur(inv,9)
 noise=np.sqrt(np.maximum(0,blur(inv**2,9)-avg**2))/avg.clip(.001)
 # Avoid bridging distinct surfaces; keep intentionally dark surfaces.
 trust=(noise<.24)&(z>z0*.72)&(rgb.max(2)>.16)
 y,x=np.where((support>.09)&trust&(np.indices(z.shape).sum(0)%2==0))
 q=a[0,y,x].copy()
 dist=np.maximum(q[:,2]*1.06,z0*1.06/avg[y,x].clip(.001))
 q[:,:3]*=(dist/q[:,2])[:,None]
 q[:,3:6]=(rgb[y,x]-.5)/.28209479
 q[:,7:10]=np.log(dist[:,None]*1.32/f)
 q[:,10:]=[1,0,0,0]
 opacity=.93*support[y,x].clip(0,1)
 q[:,6]=np.log(opacity/(1-opacity))
 head=data[:i].replace(b'element vertex 1179648',f'element vertex {n+len(q)}'.encode())
 Path(f'models/{k}B.ply').write_bytes(head+data[i:i+n*56]+q.astype('<f4').tobytes()+data[i+n*56:])
 print(k,len(q),int((holes>.25).sum()))
def compare(k):
 seq=[]
 for j in range(3):
  a,b=img(k,j),img(k+'B',j)
  t=miss(k,j);v=miss(k+'B',j)
  delta=np.abs(a.astype('f')-b).max(2)
  seq.append([int((t>.25).sum()),int((v>.25).sum()),int(((t<.02)&(delta>8)).sum()),round(float(delta.mean()),4)])
  if j==2:
   y,x=np.unravel_index(blur(delta,18).argmax(),delta.shape)
   y=int(np.clip(y,95,673));x=int(np.clip(x,95,481))
   cv2.imwrite(f'figures/{k}_check.png',np.hstack([s[y-95:y+95,x-95:x+95] for s in (a,b)]))
 print(k,seq);return seq
samples={r[0]:r[3] for r in json.loads(Path('data/browser.json').read_text())}
if len(sys.argv)==1:
 for k,z0 in samples.items():build(k,z0)
else:
 Path('data/compensation.json').write_text(json.dumps({k:compare(k) for k in samples}))
