from clean import ROOT
import copy,subprocess,time,json,csv
import numpy as np
from PIL import Image
from plane import BackPlane,trans,rgb,tensor,smooth,bundle,torch,F,BASE,srgb_to_linear_t,linear_to_srgb_t
from evaluate import layout,build,manifest,compare,check,transparency

def edited(tag):
    if 'portrait_1264' not in tag and 'test_10_portrait' not in tag and not tag.startswith('seq1_'):
        return bundle(tag)
    return tuple(np.array(Image.open(ROOT/folder/(tag+'__'+key+'.png')).convert('RGB'))
                 for folder,key in [('renders','p0'),('masks','blk'),('masks','mag')])

class Stack(BackPlane):
    def __init__(self,far,base,depth):
        self.__dict__.update(far.__dict__)
        z=tensor(depth)
        b=rgb(base[1])
        a=1-trans(b,rgb(base[2]))
        valid=(a>.97)&(z>.05)&torch.isfinite(z)
        q=torch.quantile(z[valid][::2],tensor([.34,.49,.67]))
        self.layers=[]
        for lo,hi in [(q[1],q[2]),(q[0],q[1])]:
            if hi/lo<1.04: continue
            near=F.max_pool2d((valid & (z<lo*.96)).float()[None,None],7,1,3)[0,0]
            use=valid & (near==0) & (z>=lo)&(z<hi)
            if use.sum()<64:continue
            plane=copy.copy(far)
            plane.distance=float(z[use].median())
            wt=use.float()[...,None]
            color=srgb_to_linear_t((b/a[...,None].clamp_min(.01)).clamp(0,1))
            seed=torch.cat((color*wt,wt),2).permute(2,0,1)[None]
            # Limited extension of measured depth bands. The far plane covers unknown borders.
            seed=F.avg_pool2d(seed,6,6,ceil_mode=True)
            seed=F.avg_pool2d(seed,5,1,2)
            seed=F.interpolate(seed,scale_factor=6,mode='bilinear',align_corners=False)[:,:,:z.shape[0],:z.shape[1]]
            mass=seed[:,3:]
            col=linear_to_srgb_t(seed[:,:3]/mass.clamp_min(.0001))
            plane.tex=F.pad(torch.cat((col,smooth(mass/.45)),1),(self.pad,)*4)
            self.layers.append(plane)
    def project(self,pose):
        col,c,z=super().project(pose)
        for p in self.layers:
            l,w,_=p.project(pose)
            diff=(l-col).abs().mean(2)
            w=w*.72*(1-.85*smooth((diff-.08)/.18)*c)
            total=w+(1-w)*c
            col=(col*((1-w)*c)[...,None]+l*w[...,None])/total.clamp_min(1e-6)[...,None]
            c=total
        return col,c,z

def run():
    setups={}
    rows=[]
    caps=json.loads((ROOT/'data/c04c_capture_manifest.json').read_text())
    corrected={f['tag']:f for f in caps['captures']+next(iter(caps['sequences'].values()))['frames']}
    def inputs(f):
        if f['tag'] in corrected:
            assert corrected[f['tag']]['pose']==f['pose']
        return edited(f['tag'])
    for f in manifest['captures']:
        key=f['sample'],f['width'],f['height']
        tag=f['tag']
        if f['kind']=='base':
            proxy,far=build(f)
            dep=proxy.render_maps(f['pose'],key[1],key[2],f['horizontalFov'])['z_near']
            setups[key]=proxy,far,Stack(far,bundle(tag),dep)
        proxy,far,stack=setups[key]
        im=inputs(f)
        out,mix,_=stack.render(f['pose'],im)
        rows.append(dict(tag=tag,depths=[p.distance for p in [far]+stack.layers],**check(im,out,mix)))
        if tag.startswith('repro_portrait'):
            bef=far.render(f['pose'],bundle(tag))[0]
            mid=far.render(f['pose'],im)[0]
            x=770 if tag.endswith('base') else (980 if tag.endswith('L5') else 530)
            if tag.endswith('base'):
                source=Image.open(ROOT.parents[1]/'ML-SHARP/test-library/images/10_portrait_by_car.jpg')
                scale=12661.875*np.tan(np.radians(f['pose']['fov']/2))*2/key[1]
                ref=np.array(source.transform((1264,805),Image.Transform.AFFINE,
                    (scale,0,1536-scale*632,0,scale,2268-scale*402.5),Image.Resampling.BICUBIC))
                layout([a[325:705,x:x+284] for a in [ref,bef,out]],['Source JPG','C-04D','C-04E']).save(ROOT/'figures/arm.png')
                yv,xv=np.indices(ref.shape[:2])
                mask=np.zeros(ref.shape[:2],bool)
                for xx,yy in [(966,500),(931,575),(894,615)]:
                    mask|=(xv-xx)**2+(yv-yy)**2<=9**2
                print('arm MAE',mask.sum(),*[np.abs(a[mask].astype(float)-ref[mask]).mean() for a in [bef,mid,out]])
            layout([a[325:705,x:x+284] for a in [bef,mid,out]],['D  原模型','E  点修正','E  点修正 + 分层']).save(ROOT/'figures'/(tag+'.png'))
    (ROOT/'data/static.json').write_text(json.dumps(rows,indent=2))
    for k,seq in manifest['sequences'].items():
        w,h,hf=seq['width'],seq['height'],seq['horizontalFov']
        proxy,far,stack=setups[(seq['sample'],w,h)]
        prev=None
        stats=[]
        name=k[:4]
        enc=subprocess.Popen([str(ROOT.parents[1]/'tools/ffmpeg-win-x86_64-v7.1.exe'),'-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24','-s',f'{(w+6)*3}x{h+40+h%2}','-r','12','-i','-','-c:v','libx264','-preset','veryfast','-crf','17','-pix_fmt','yuv420p',str(ROOT/'videos'/(name+'.mp4'))],stdin=subprocess.PIPE)
        try:
            for f in seq['frames']:
                i,pose=f['idx'],f['pose']
                imgs=bundle(f['tag'])
                im=inputs(f) if name=='seq1' else imgs
                dm=proxy.render_maps(pose,w,h,hf)
                a=far.render(pose,imgs)[0]
                b=stack.render(pose,imgs)[0]
                start=time.perf_counter()
                c,mix,_=stack.render(pose,im) if name=='seq1' else (b,None,None)
                row=dict(frame=i)
                if name=='seq1':
                    row.update(ms=(time.perf_counter()-start)*1000,**check(im,c,mix))
                mask=(transparency(imgs)>.15).astype(np.uint8)
                now=(pose,dm['z_near'],a,b,mask)
                if prev is not None:
                    row.update(compare(prev,now,hf))
                    if pose==prev[0]:
                        assert np.array_equal(last,c)
                else: first=c.copy()
                prev,last=now,c
                stats.append(row)
                if i==47:assert np.array_equal(first,c)
                frames=[imgs[0],a,c]
                frame=layout(frames,['P0  原始画面','D  单层','E  分层 + 手臂修正' if name=='seq1' else 'E  分层'])
                enc.stdin.write(frame.tobytes())
                if i==14:frame.save(ROOT/'figures'/(name+'.png'))
        finally:
            enc.stdin.close()
            assert enc.wait()==0
        (ROOT/'data'/(name+'.json')).write_text(json.dumps(stats))
        moving=[r for r in stats if r.get('n',0)]
        print(name, [sum(r[key]*r['n'] for r in moving)/sum(r['n'] for r in moving) for key in ('p0','p3')])
if __name__=='__main__':run()
