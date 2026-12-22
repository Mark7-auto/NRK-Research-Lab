from pathlib import Path
import numpy as np,subprocess as sp
from PIL import Image,ImageDraw
ff='../../tools/ffmpeg-win-x86_64-v7.1.exe'
def frames(k,w,h):
    return np.frombuffer(sp.check_output([ff,'-v','error','-i',f'data/{k}.mp4','-vf',f'scale={w}:{h},setpts=N/(30*TB)','-fps_mode','passthrough','-pix_fmt','rgb24','-f','rawvideo','-']),np.uint8).reshape(-1,h,w,3)
if __name__=='__main__':
    out=Image.new('RGB',(800,1120))
    for j,k in enumerate([4,5,9,10,14,17,0]):
        b=Path(f'data/{k}.jpg').read_bytes()
        o=b.find(b'ftyp')-4
        assert o>0
        Path(f'data/{k}.mp4').write_bytes(b[o:])
        a=frames(k,120,160)
        print(k,len(a))
        for i,n in enumerate(np.linspace(0,len(a)-1,6).astype(int)):
            out.paste(Image.fromarray(a[n]),(48+124*i,160*j))
        ImageDraw.Draw(out).text((5,160*j+30),str(k))
    out.save('data/motion.jpg')


