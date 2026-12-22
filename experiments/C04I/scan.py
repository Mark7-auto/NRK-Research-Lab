import subprocess as sp,io,re,json
from PIL import Image,ImageDraw,ImageOps
def adb(cmd):return sp.check_output(['adb','exec-out',cmd])
names=[x for x in adb('ls -t /sdcard/DCIM/Camera | head -100').decode().splitlines() if re.fullmatch(r'IMG[0-9_]+\.jpg',x)][:45]
sheet=Image.new('RGB',(800,1125))
for i,name in enumerate(names):
    b=adb('head -c 131072 /sdcard/DCIM/Camera/'+name)
    off=b.find(b'\xff\xd8',2)
    try:
        im=Image.open(io.BytesIO(b[off:]))
        im.thumbnail((158,104))
        sheet.paste(im,(160*(i%5),125*(i//5)))
    except Exception:pass
    ImageDraw.Draw(sheet).text((160*(i%5),125*(i//5)+105),str(i)+' '+name[7:-4]+' '+str(b'MotionPhoto' in b or b'MicroVideo' in b))
sheet.save('data/thumb.png')
open('data/names.json','w').write(json.dumps(names))
