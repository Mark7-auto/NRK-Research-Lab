from scene import *
from PIL import Image,ImageDraw,ImageFont
import csv,subprocess
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',18)
names={'river':'小河','lamp':'台灯','building':'建筑','person':'人像'}
def panel(images,labels):
 h,w=images[0].shape[:2];im=Image.new('RGB',((w+4)*len(images)-4,h+38),'#131c26')
 draw=ImageDraw.Draw(im)
 for j,(x,l) in enumerate(zip(images,labels)):
  im.paste(Image.fromarray(x[:,:,::-1]),(j*(w+4),38))
  draw.text((j*(w+4)+8,6),l,font=font,fill='white')
 return np.asarray(im)[:,:,::-1]
def trip(k,i):
 return [read(f'{k}{s}_{i}',Path('.')) for s in ['','B','R']]
def crop(r):
 x,y=r
 return np.s_[y-70:y+70,x-94:x+94]
def peak(t):
 c=cv2.boxFilter((t>.25).astype('f'),-1,(55,48))
 y,x=np.unravel_index(c.argmax(),c.shape)
 return int(np.clip(x,94,482)),int(np.clip(y,70,698))
def closeup(k,i):
 t=trip(k,i)
 sl=crop(peak(t[0][1]))
 return panel([cv2.resize(a[sl],(282,210),interpolation=cv2.INTER_CUBIC) for a,b in t],[names[k]+' · 原模型','C04Q','C04R'])
if __name__=='__main__':
 rows=list(csv.DictReader(open('data/metrics.csv')))
 indices={}
 for k in samples:
  indices[k]=int(max([r for r in rows if r['model']==k and 0<int(r['frame'])<29 and int(r['frame'])!=20],key=lambda r:int(r['Q']))['frame'])
 print(indices)
 cv2.imwrite('figures/details.png',np.vstack([closeup(k,i) for k,i in indices.items()]))
 cv2.imwrite('figures/end.png',np.vstack([closeup(k,29) for k in samples]))

