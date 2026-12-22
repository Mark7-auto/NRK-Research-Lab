from clean import ROOT
from plane import *
from clean import ROOT
from layers import edited,manifest
from PIL import ImageDraw,ImageFont
import subprocess
seq=next(iter(manifest['sequences'].values()))
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',19)
enc=subprocess.Popen([str(ROOT.parents[1]/'tools/ffmpeg-win-x86_64-v7.1.exe'),'-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24','-s','720x490','-r','12','-i','-','-c:v','libx264','-pix_fmt','yuv420p','-crf','15','-movflags','+faststart',str(ROOT/'videos/arm.mp4')],stdin=subprocess.PIPE)
for f in seq['frames']:
    p,r,u,n=camera_basis_t(f['pose'])
    v=tensor([-285*2.77/3528,0,2.77])-p
    x=int(round(632+3528*float(v@r)/float(v@n)))
    left=min(max(0,x-180),904)
    frame=Image.new('RGB',(720,490),'#131820')
    for j,src in enumerate([bundle,edited]):
        frame.paste(Image.fromarray(src(f['tag'])[0][295:745,left:left+360]),(360*j,40))
        ImageDraw.Draw(frame).text((360*j+12,6),['原模型','仅修正遮挡点'][j],font=font,fill='white')
    enc.stdin.write(frame.tobytes())
enc.stdin.close()
assert enc.wait()==0
