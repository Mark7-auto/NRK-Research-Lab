import numpy as np
from PIL import Image,ImageDraw
a=np.load('../C04I/data/4.npy',mmap_mode='r')
def grid(v):
    im=Image.fromarray(v[:460,180:500]).resize((480,690))
    d=ImageDraw.Draw(im)
    for x in range(0,320,20):
        for y in range(0,460,20):
            d.point((x*1.5,y*1.5),fill='red')
        d.text((x*1.5,2),str(x+180),fill='red')
    for y in range(20,460,20):d.text((0,y*1.5),str(y),fill='red')
    return np.array(im)
Image.fromarray(np.hstack([grid(a[i]) for i in [45,20,89]])).save('figures/grid.png')

