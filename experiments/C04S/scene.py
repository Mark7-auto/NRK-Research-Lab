from pathlib import Path
import json,cv2,numpy as np,sys
Q=Path('../C04Q')
samples={r[0]:r[3] for r in json.loads((Q/'data/browser.json').read_text())}
def raw(k):
 p=Path('G:/NRK-Backups/HEIC-OPPO-20261217/portrait.ply') if k=='river' else Path('../C04I/models/I%d.ply'%dict(building=10,person=4,lamp=17)[k])
 b=p.read_bytes()
 i=b.index(b'\n',b.index(b'end_header'))+1
 n=1179648
 a=np.frombuffer(b,'<f4',n*14,i).reshape(2,768,768,14)
 fx=np.frombuffer(b,'<f4',25,i+n*56)[16]
 w,h=np.frombuffer(b,'<u4',2,i+n*56+100)
 return a,float(fx*768/h),b[:i],b[i+n*56:]
def read(tag,base=Q):
 def load(d,b):return cv2.imread(str(base/d/(tag+'__'+b+'.png')))
 return load('renders','p0'),np.maximum(0,load('masks','mag')[:,:,0].astype('f')-load('masks','blk')[:,:,0])/255
if __name__=='__main__':
 panels=[]
 for k in samples:
  a,f,*_=raw(k)
  print(k,f,a[0,130,130,:2]*f/a[0,130,130,2])
  row=[]
  for j in [1,2]:
   im,m=read(f'{k}_{j}')
   im[m>.25]=[0,255,150]
   row.append(cv2.resize(im,(270,360),interpolation=cv2.INTER_AREA))
  panels.append(np.hstack(row))
 cv2.imwrite('figures/grid.jpg',np.vstack([np.hstack(panels[:2]),np.hstack(panels[2:])]))
