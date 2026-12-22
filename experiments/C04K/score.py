from pathlib import Path
import numpy as np,json,cv2
from PIL import Image,ImageFont,ImageDraw
def metric(m,err):
    return dict(n=int(m.sum()),mae=round(float(err[m].mean()),3) if m.any() else None)
def strip(items):
    canvas=Image.new('RGB',(404*len(items),304),'#182028')
    for i,(name,a) in enumerate(items):
        ImageDraw.Draw(canvas).text((404*i+8,5),name,font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',17),fill='white')
        canvas.paste(Image.fromarray(a[:,:,::-1]),(404*i,36))
    return np.asarray(canvas)
def evaluate():
    plan=json.loads(Path('split.json').read_text())
    results={}
    for i in plan['hold']:
        truth=cv2.resize(cv2.imread(plan['files'][i],cv2.IMREAD_COLOR|cv2.IMREAD_IGNORE_ORIENTATION),(400,268),interpolation=cv2.INTER_AREA)
        a,b=[np.load(f'{mode}/view{i}.npz') for mode in ['official','estimated']]
        am,bm=[np.isfinite(r['z']) for r in (a,b)]
        common=am&bm
        truthlum=cv2.cvtColor(truth,cv2.COLOR_BGR2GRAY)
        stats=dict(both=int(common.sum()),only_official=int((am&~bm).sum()),only_estimated=int((bm&~am).sum()),both_missing=int((~am&~bm).sum()))
        bad=[]
        show=[]
        for mode,row,m in [('official',a,am),('estimated',b,bm)]:
            color=row['img']
            lum=cv2.cvtColor(color,cv2.COLOR_BGR2GRAY)
            error=lambda x:abs(x.astype('f')-truth).mean(2)
            e=error(color)
            first=np.isfinite(row['single'])
            dark=m&(lum<38)&(truthlum>75)
            wrong=m&(e>35)
            bad.append(wrong)
            patch=row['patch']
            stats[mode]=dict(measured=metric(m,e),common=metric(common,e),first=metric(first,error(row['first'])),new_real=metric(m&~first,e),wrong=metric(wrong,e),dark=metric(dark,e),source=metric(patch,e),telea=metric(patch,error(row['telea'])),missing=int((~m&~patch).sum()))
            vis=color.copy()
            vis[~m&~patch]=[120,45,88]
            show.append(vis)
        stats['both_bad']=int((bad[0]&bad[1]).sum())
        results[i]=stats
        mask=(truth*.26).astype('uint8')
        mask[am&~bm]=[0,180,245]
        mask[bm&~am]=[245,185,0]
        mask[~am&~bm]=[120,45,88]
        mask[bad[0]&bad[1]]=[45,45,245]
        fig=strip([('保留照片',truth),('官方位姿',show[0]),('自估位姿',show[1]),('覆盖与错色',mask)])
        Image.fromarray(fig).save(f'results/{i}.png')
    Path('results/errors.json').write_text(json.dumps(results,indent=2))
    for mode in ['official','estimated']:
        print(mode)
        for key in ['first','measured','new_real','common','dark','wrong','source','telea']:
            cells=[r[mode][key] for r in results.values()]
            n=sum(c['n'] for c in cells)
            print(key,n,round(n/(4*400*268)*100,3),round(sum(c['n']*(c['mae'] or 0) for c in cells)/max(n,1),3))
    for key in ['both','only_official','only_estimated','both_missing','both_bad']:
        print(key,sum(r[key] for r in results.values()))
if __name__=='__main__':evaluate()
