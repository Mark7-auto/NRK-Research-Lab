from model import *
import subprocess,json
from PIL import Image,ImageDraw,ImageFont
ff=Path('../../tools/ffmpeg-win-x86_64-v7.1.exe').resolve()
def frames(k,j):
 return read(f'../C04_river_gallery/renders/{k}_{j}__p0.png'),read(f'renders/riverPlus_{k}_{j}__p0.png')
def encode(name,w,h):
 return subprocess.Popen([str(ff),'-v','error','-y','-f','rawvideo','-s',f'{w}x{h}','-pix_fmt','bgr24','-r','24','-i','-','-c:v','libx264','-crf','13','-preset','veryfast','-pix_fmt','yuv420p','-movflags','+faststart',f'videos/{name}.mp4'],stdin=subprocess.PIPE)
def pair(x,y):
 im=Image.new('RGB',(2*x.shape[1]+6,x.shape[0]+54),'#141d23')
 for h,(f,label) in enumerate(((x,'原模型'),(y,'树冠补偿'))):
  dx=h*(x.shape[1]+6)
  im.paste(Image.fromarray(f[:,:,::-1]),(dx,54))
  ImageDraw.Draw(im).text((dx+14,10),label,font=font,fill='white')
 return np.asarray(im)[:,:,::-1]
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',23)
def test():
 old=json.loads(Path('../C04_river_gallery/data/water.json').read_text())['captures']
 new=json.loads(Path('data/full_riverPlus.json').read_text())['captures']
 assert len(old)==len(new)==240
 assert all(r['pose']==s['pose'] and s['tag']=='riverPlus_'+r['tag'] for r,s in zip(old,new))
 p=Path('models/riverPlus.ply').read_bytes()
 k=p.index(b'end_header\n')+11
 assert p[k:k+n*56]==data[i:i+n*56:] and p[-len(data[i+n*56:]):]==data[i+n*56:]
 assert hashlib.sha256(data).hexdigest()=='f22b13d8d605f01714971067c8919f35c4f18483061fa14cddc231bee29f0b09'
 for k in ('cruise','sprint'):
  solo=encode(k,648,864);ab=encode(k+'_compare',1302,918)
  metrics=[]
  for j in range(120):
   x,y=frames(k,j)
   solo.stdin.write(y.tobytes());ab.stdin.write(pair(x,y).tobytes())
   t=alpha(f'riverPlus_{k}_{j}')[:410,:190]
   diff=abs(x.astype('f')-y)
   row=[j,int((t>.25).sum()),float(t.mean()),float(diff.mean()),float(diff[500:].mean())]
   if j in (0,30,60,84,105,119):
    before=alpha(f'river_{k}_{j}')[:410,:190]
    row.extend([int((before>.25).sum()),float(before.mean())])
   metrics.append(row)
  for s in (solo,ab):
   s.stdin.close();assert s.wait()==0
  print(k,metrics[-1],metrics[0],max(r[1] for r in metrics),max(r[4] for r in metrics),flush=True)
  Path(f'data/{k}.json').write_text(json.dumps(metrics))
  cv2.imwrite(f'figures/{k}.png',pair(*[cv2.resize(v[:375,:246],(369,562)) for v in frames(k,119)]))
  for name in [k,k+'_compare']:
   out=subprocess.check_output([str(ff),'-v','error','-xerror','-i',f'videos/{name}.mp4','-vf','scale=48:64','-f','rawvideo','-pix_fmt','rgb24','-'])
   assert len(out)==120*48*64*3
if __name__=='__main__':test()
