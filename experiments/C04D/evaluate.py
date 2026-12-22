from plane import *
from c04c_repair import repair_frame,P3HistoryCache
from motion_check import compare
from c04c_common import verify_input_ply_hashes
from PIL import ImageDraw,ImageFont
import csv,subprocess

manifest=json.loads((BASE/'data/c04c_capture_manifest.json').read_text())
assert len(verify_input_ply_hashes())==5
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',18)
def layout(frames,labels):
    h,w=frames[0].shape[:2]
    im=Image.new('RGB',((w+6)*3,h+40+h%2),'#131820')
    for i,(arr,label) in enumerate(zip(frames,labels)):
        im.paste(Image.fromarray(arr),(i*(w+6)+3,36))
        ImageDraw.Draw(im).text((i*(w+6)+10,5),label,font=font,fill='white')
    return im
labels=['P0  原始画面','P3  逐帧修补','D  固定背景层']
def transparency(images):
    _,b,m=images
    return trans(rgb(b),rgb(m)).cpu().numpy()
def check(img,out,mix):
    t=transparency(img)
    assert np.array_equal(out[t<=.149],img[0][t<=.149])
    assert np.isfinite(mix).all()
    return dict(defect=int((t>.15).sum()),active=int((mix>.02).sum()),support=float(mix.sum()))
def build(f):
    w,h,hf=f['width'],f['height'],f['horizontalFov']
    proxy=PlyDepthAnisoProxy(f['sample'])
    dm=proxy.render_maps(f['pose'],w,h,hf)
    imgs=bundle(f['tag'])
    start=time.perf_counter()
    p=BackPlane(f['pose'],hf,imgs,dm['z_near'])
    torch.cuda.synchronize()
    p.init_ms=(time.perf_counter()-start)*1000
    return proxy,p
def measure(prev,now,hf):
    p,z,a,b,c,mask=prev
    q,y,d,e,f,m=now
    r=compare((p,z,a,b,mask),(q,y,d,e,m),hf)
    s=compare((p,z,a,c,mask),(q,y,d,f,m),hf)
    return dict(hold=r['hold'],n=r.get('n',0),P0=r['p0'],P3=r['p3'],D=s['p3'])
def run():
    layers={}
    results=[]
    for f in manifest['captures']:
        key=(f['sample'],f['width'],f['height'])
        if f['kind']=='base':
            layers[key]=build(f)
        proxy,p=layers[key]
        imgs=bundle(f['tag'])
        out,mix,_=p.render(f['pose'],imgs)
        results.append(dict(tag=f['tag'],distance=p.distance,donors=p.donors,**check(imgs,out,mix)))
    with open(ROOT/'data/static.csv','w',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    for k,seq in manifest['sequences'].items():
        w,h,hf=seq['width'],seq['height'],seq['horizontalFov']
        proxy,p=layers[(seq['sample'],w,h)]
        assert seq['basePose']==next(c['pose'] for c in manifest['captures'] if c['sample']==seq['sample'] and c['width']==w and c['kind']=='base')
        cache=P3HistoryCache()
        prev=None
        stats=[]
        name=k[:4]
        enc=subprocess.Popen([str(ROOT.parent.parent/'tools/ffmpeg-win-x86_64-v7.1.exe'),'-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24','-s',f'{(w+6)*3}x{h+40+h%2}','-r','12','-i','-','-c:v','libx264','-preset','veryfast','-crf','17','-pix_fmt','yuv420p',str(ROOT/'videos'/(name+'.mp4'))],stdin=subprocess.PIPE)
        try:
            for f in seq['frames']:
                i,pose=f['idx'],f['pose']
                imgs=bundle(f['tag'])
                dm=proxy.render_maps(pose,w,h,hf)
                a=imgs[0]
                b=repair_frame('P3',*imgs,pose,w,h,hf,dm,cache=cache,frame_idx=i,blend_space='srgb',is_center_frame=i==0)['rgb_u8']
                torch.cuda.synchronize()
                start=time.perf_counter()
                c,mix,plane_z=p.render(pose,imgs)
                dt=(time.perf_counter()-start)*1000
                row=dict(frame=i,ms=dt,**check(imgs,c,mix))
                t=transparency(imgs)
                # Common eligibility from raw alpha, independent of algorithm acceptance.
                mask=(t>.15).astype(np.uint8)
                now=pose,dm['z_near'],a,b,c,mask
                if prev is not None:
                    row.update(measure(prev,now,hf))
                else:
                    first=c.copy()
                prev=now
                stats.append(row)
                if i==47:
                    assert np.array_equal(first,c)
                frame=layout([a,b,c],labels)
                enc.stdin.write(frame.tobytes())
                if i==14:
                    x,y,ww,hh={'seq1':(635,250,330,355),'seq2':(202,50,360,370),'seq3':(0,0,260,360)}[name]
                    layout([arr[y:y+hh,x:x+ww] for arr in (a,b,c)],labels).save(ROOT/'figures'/(name+'.png'))
                    frame.save(ROOT/'figures'/(name+'_full.png'))
                    Image.fromarray((mix*255).astype(np.uint8)).save(ROOT/'figures'/(name+'_weight.png'))
        finally:
            enc.stdin.close()
            assert enc.wait()==0
        (ROOT/'data'/(name+'.json')).write_text(json.dumps(dict(key=k,init_ms=p.init_ms,frames=stats),indent=2))
        print(name,'done')
if __name__=='__main__':
    run()
