from pathlib import Path
from PIL import Image,ImageFont,ImageDraw
import json,subprocess,sys
D=Path(__file__).resolve().parent
ff=D.parents[1]/'tools/ffmpeg-win-x86_64-v7.1.exe'
names={'push':'耳机 · 直线推进','bank':'耳机 · 侧倾靠近','rush':'耳机 · 贴边飞过','low':'台灯 · 贴桌面飞行','portrait':'人物 · 升起推进','glide':'楼景 · 缓升','rise':'楼景 · 高位爬升','pass':'楼景 · 侧掠树冠'}
poses=sum([json.loads((D/f'data/{k}.json').read_text())['captures'] for k in ('poses','extra')],[])
assert len(poses)==768 and len({p['tag'] for p in poses})==768
assert len({p['pose']['fov'] for p in poses})==1
def img(k,i):
 return Image.open(D/f'renders/{k}_{i}__p0.png').convert('RGB')
def movie(file,ks):
 cmd=[str(ff),'-v','error','-y','-f','rawvideo','-s','576x768','-pix_fmt','rgb24','-r','24','-i','-','-c:v','libx264','-crf','14','-preset','veryfast','-pix_fmt','yuv420p','-movflags','+faststart',str(D/f'videos/{file}.mp4')]
 p=subprocess.Popen(cmd,stdin=subprocess.PIPE)
 for k in ks:
  for i in range(96):p.stdin.write(img(k,i).tobytes())
 p.stdin.close();assert p.wait()==0
 raw=subprocess.check_output([str(ff),'-v','error','-xerror','-i',cmd[-1],'-vf','scale=48:64','-f','rawvideo','-pix_fmt','rgb24','-'])
 assert len(raw)==48*64*3*96*len(ks)
 print(file,len(ks)*4,flush=True)
for k in names:movie(k,[k])
main=sys.argv[1].split(',')
movie('flight',main)
movie('limits',[k for k in names if k not in main])
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',19)
canvas=Image.new('RGB',(880,330*len(main)),'#101620')
draw=ImageDraw.Draw(canvas)
for i,k in enumerate(main):
 draw.text((9,330*i+5),names[k],font=font,fill='white')
 for j,n in enumerate((0,36,59,95)):
  canvas.paste(img(k,n).resize((216,288),Image.Resampling.LANCZOS),(220*j,330*i+35))
canvas.save(D/'figures/routes.jpg',quality=94)
(D/'data/cuts.json').write_text(json.dumps(dict(main=main,labels=names),ensure_ascii=False),encoding='utf8')
