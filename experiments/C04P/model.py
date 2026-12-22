from pathlib import Path
import numpy as np,cv2,hashlib,sys
src=Path('G:/NRK-Backups/HEIC-OPPO-20261217/portrait.ply')
data=src.read_bytes()
i=data.index(b'end_header\n')+11
n=1179648
a=np.frombuffer(data,'<f4',n*14,i).reshape(2,768,768,14)
z=a[...,2]
def read(s):return cv2.imread(str(s))
def alpha(tag):
 b=read('masks/'+tag+'__blk.png')
 m=read('masks/'+tag+'__mag.png')
 return np.maximum(0,m[:,:,0].astype('f')-b[:,:,0])/255
def save(k,g):
 assert np.isfinite(g).all()
 Path('models/'+k+'.ply').write_bytes(data[:i]+g.astype('<f4').tobytes()+data[i+n*56:])
if __name__=='__main__':
 print(data[-4:],hashlib.sha256(data).hexdigest())
 for k in ['sprint','cruise']:
  for j in [0,60,84,105,119]:
   t=alpha(f'river_{k}_{j}')[:410,:190]
   print(k,j,t.mean(),(t>.25).sum(),t.max())
 for j in range(2):
  r=a[j,:350,110:235]
  print(j,np.percentile(r[:,:,:10],[10,50,90],axis=(0,1)).round(3))
  cv2.imwrite(f'figures/z{j}.png',cv2.applyColorMap(np.clip(4000/z[j],0,255).astype('uint8'),2))
 print(a[0,200,130],a[0,230,550])
