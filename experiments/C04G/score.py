from auto import *
from PIL import ImageDraw,ImageFont
import subprocess
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',18)
def strip(arrays,labels):
    h,w=arrays[0].shape[:2]
    out=Image.new('RGB',((w+4)*len(labels),h+36),'#121820')
    for i,(a,l) in enumerate(zip(arrays,labels)):
        out.paste(Image.fromarray(a),(i*(w+4),36))
        ImageDraw.Draw(out).text((i*(w+4)+6,5),l,font=font,fill='white')
    return out
def score(k,box):
    old=frame(k+'raw_0')
    new=frame(k+'auto_0')
    ref=np.asarray(Image.open(ROOT/'figures'/(k+'_ref.png')))
    diff=np.abs(old.astype(float)-new).max(2)
    changed=diff>5
    e,f=[np.abs(a.astype(float)-ref).mean(2) for a in [old,new]]
    dark=(ref.max(2)<70)
    def summary(m):
        return [int(m.sum()),round(float(e[m].mean()),2),round(float(f[m].mean()),2),int(((f-e>5)&m).sum())] if m.any() else [0]
    x,y,w,h=box
    roi=np.zeros_like(changed);roi[y:y+h,x:x+w]=True
    strip([a[y:y+h,x:x+w] for a in [ref,old,new]],['原始照片','原模型','自动筛选']).save(ROOT/'figures'/(k+'_crop.png'))
    heat=np.zeros_like(old)
    heat[changed]=[109,113,130]
    heat[changed&(e-f>5)]=[80,220,140]
    heat[changed&(f-e>5)]=[255,80,60]
    strip([old,new,heat],['原模型','自动筛选','变化区域  绿改善  红退化']).save(ROOT/'figures'/(k+'_map.png'))
    return dict(changed=summary(changed),dark=summary(dark&changed),roi=summary(roi),roi_changed=summary(roi&changed),outside=summary(changed&~roi))
if __name__=='__main__':
    results={k:score(k,box) for k,box in {'10':(488,400,244,350),'15':(230,620,240,350),'02':(520,180,240,350),'06':(0,655,240,350)}.items()}
    (ROOT/'data/scores.json').write_text(json.dumps(results,indent=2))
    print(results)
