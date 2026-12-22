from auto import *
from surface import Surface
import torch,torch.nn.functional as F
sys.path.insert(0,str(ROOT.parent/'C04D'))
from plane import BackPlane,trans,rgb,smooth
from c04c_common import SAMPLES,PlyDepthAnisoProxy
from score import strip
import subprocess
def bundle(tag):
    return tuple(frame(tag,s).copy() for s in ('p0','blk','mag'))
def dark_guard(im):
    # Protect mixed coverage immediately adjacent to opaque dark strands or
    # a real high-contrast contour. Never classify dark RGB as a hole.
    col=rgb(im[0])
    t=trans(rgb(im[1]),rgb(im[2]))
    lum=col@col.new_tensor([.299,.587,.114])
    def dilate(x,r):
        return F.max_pool2d(x[None,None],2*r+1,1,r)[0,0]
    opaque=t<.09
    shadow=dilate(opaque.float()*smooth((.38-lum)/.16),4)
    high=dilate(opaque.float()*lum,3)
    low=1-dilate(opaque.float()*(1-lum),3)
    contour=smooth((high-low-.13)/.16)
    protection=torch.maximum(shadow,contour)[None,None]
    for _ in range(2):
        protection=F.avg_pool2d(protection,7,1,3,count_include_pad=False)
    return (smooth(protection[0,0]/.72)*smooth((.92-t)/.32)).cpu().numpy()
def combine(im,bg):
    factor=dark_guard(im)
    base=im[0].astype(np.float32)
    return np.rint(base+(bg.astype(np.float32)-base)*(1-factor[...,None])).astype(np.uint8)
def regions(ref):
    arr=ref.astype('f')
    edge=np.zeros(arr.shape[:2],bool)
    for ax in [0,1]:
        d=(abs(arr-np.roll(arr,1,axis=ax)).max(2)>30)
        edge |= d|np.roll(d,-1,axis=ax)
    edge=np.asarray(Image.fromarray(edge.astype('uint8')).filter(ImageFilter.MaxFilter(5)))>0
    return {'dark':ref.max(2)<70,'edge':edge,'smooth':~edge}
def evaluate(ref,before,after,valid):
    a=before.astype(float)
    b=after.astype(float)
    e,f=[abs(v-ref).mean(2) for v in (a,b)]
    ch=(abs(a-b).max(2)>5)&valid
    def measure(m):
        return [int(m.sum()),int((m&(f-e>5)).sum()),float((e-f)[m].sum())]
    stats={name:measure(mask&ch) for name,mask in regions(ref).items()}
    stats['changed']=measure(ch)
    # Error of local RGB differences relative to within-region gradients in reference.
    gradients=[]
    for ax in [0,1]:
        def grad(x):return np.diff(x.astype('f'),axis=ax)
        delta=grad(ref)
        mask=(abs(delta).max(2)<16)&(np.diff(ch.astype(int),axis=ax)!=0)
        mask |= (abs(delta).max(2)<16)&(np.diff(ch.astype(int).cumsum(axis=ax),axis=ax)>0)
        mask &= np.diff(valid.astype(int),axis=ax)==0
        gradients.append(np.stack([abs(grad(v)-delta).mean(2)[mask] for v in (a,b)]))
    g=np.concatenate(gradients,1)
    stats['gradient']=[g.shape[1],*(g.mean(1).tolist() if g.shape[1] else [0,0])]
    return stats

def reference_weight(ref,pose,depth,old,proposal,horizontal=False):
    # This harness uses X translation only. For other trajectories, reject.
    assert pose['angles']==dict(x=0,y=-180,z=0) and pose['position']['z']==pose['position']['y']==0
    h,w=depth.shape
    f=(w/2 if horizontal else h/2)/np.tan(np.radians(pose['fov']/2))
    dev=depth.device
    x=torch.arange(w,device=dev)[None,:]-pose['position']['x']*f/depth.clamp_min(.05)
    y=torch.arange(h,device=dev)[:,None].expand_as(x)
    grid=torch.stack(((x+.5)*2/w-1,(y+.5)*2/h-1),2)
    src=F.grid_sample(ref,grid[None],align_corners=False)[0].permute(1,2,0)
    a,b=rgb(old),rgb(proposal)
    err=lambda v:abs(v-src).mean(2)
    # Continuous local improvement; protect near-black fabric and high-gradient boundaries.
    gain=err(a)-err(b)
    peak=src.amax(2)
    boundary=torch.maximum(abs(src-src.roll(1,1)).amax(2),abs(src-src.roll(-1,1)).amax(2))
    weight=smooth((gain-.008)/.045)*smooth((peak-.28)/.115)*(1-smooth((boundary-.08)/.19))
    weight*=((x>1)&(x<w-2)&(depth>.05)&torch.isfinite(depth))
    coherent=F.avg_pool2d(weight[None,None],5,1,2)[0,0]
    return (weight*smooth(coherent/.54)).cpu().numpy()[...,None]
def blend(a,b,w):
    return np.rint(a.astype('f')+(b.astype('f')-a)*w).clip(0,255).astype('uint8')
def support_rect(k,pose):
    _,m,im,*_=inputs(k)
    focal=512/np.tan(np.radians(pose['fov']/2))
    scale=m['intrinsic'][0]/focal
    y,x=np.ogrid[:1024,:768]
    return (abs(x+.5-384)*scale<im.width/2)&(abs(y+.5-512)*scale<im.height/2)

def run(k,caps):
    path=files(k)[1]
    SAMPLES[k]={'ply':path}
    proxy=PlyDepthAnisoProxy(k)
    frames=[f for f in caps if f['group']==k]
    assert len(frames)==25 and not frames[0]['horizontalFov']
    pose=frames[-1]['pose']
    depth=proxy.render_maps(pose,768,1024,False)['z_near']
    raw=bundle(k+'raw_24')
    layer=BackPlane(pose,False,raw,depth)
    changed=len(np.load(ROOT/'data'/(k+'safe.npy')))
    mode='wide' if changed else 'raw'
    ref=np.asarray(Image.open(ROOT/'figures'/(k+'_ref.png')))
    valid=support_rect(k,pose)
    stats={'strict_points':changed}
    if changed:
        surf=Surface(k,pose,raw[0],False)
        SAMPLES['new']={'ply':ROOT/'data'/(k+'wide.ply')}
        new=PlyDepthAnisoProxy('new')
        refgpu=rgb(ref.copy()).permute(2,0,1)[None]
        stats['proposal_points']=len(np.load(ROOT/'data'/(k+'wide.npz'))['idx'])
    enc=subprocess.Popen([str(ROOT.parents[1]/'tools/ffmpeg-win-x86_64-v7.1.exe'),'-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24','-s','1544x2120','-r','12','-i','-','-vf','scale=1158:1590','-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p','-crf','16','-movflags','+faststart',str(ROOT/'videos'/(k+'.mp4'))],stdin=subprocess.PIPE)
    counts=[]
    if changed:
        detail=subprocess.Popen([str(ROOT.parents[1]/'tools/ffmpeg-win-x86_64-v7.1.exe'),'-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24','-s','912x436','-r','12','-i','-','-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p','-crf','15',str(ROOT/'videos'/(k+'_detail.mp4'))],stdin=subprocess.PIPE)
    try:
        for i in range(1,25):
            p=frames[i]['pose']
            old=bundle(k+'raw_'+str(i))
            im=bundle(k+mode+'_'+str(i)) if changed else old
            a,b=old[0],im[0]
            c=layer.render(p,old)[0]
            bg=layer.render(p,im)[0] if changed else c
            d=combine(old,c)
            if changed:
                z=torch.as_tensor(new.render_maps(p,768,1024,False)['z_near'],device=refgpu.device)
                weight=reference_weight(refgpu,p,z,a,b)
                b=blend(a,b,weight)
                d=blend(d,combine(im,bg),weight)
                bg=blend(c,bg,weight)
            t=trans(rgb(im[1]),rgb(im[2])).cpu().numpy()
            t0=trans(rgb(old[1]),rgb(old[2])).cpu().numpy()
            keep=(t<=.15)&(t0<=.15)
            assert np.array_equal(d[keep],b[keep])
            if changed:
                prior=d
                d,coverage=surf.apply(p,d)
                b,_=surf.apply(p,b)
                bg,_=surf.apply(p,bg)
                if i==24:
                    stats['before_soft']=evaluate(ref,a,prior,valid)
                    x,y={'10':(478,392),'15':(220,610)}[k]
                    strip([v[y:y+380,x:x+268] for v in [ref,a,prior,d]],['原照','原模型','硬边保护','柔和修正']).save(ROOT/'figures'/(k+'_soft.png'))
            if i==24 and changed:
                strict=bundle(k+'safe_24')[0]
                stats['strict']=evaluate(ref,a,strict,valid)
                x,y={'10':(478,392),'15':(220,610)}[k]
                strip([v[y:y+380,x:x+268] for v in [ref,a,strict,d]],['原照','原模型','严格筛选','联合修正']).save(ROOT/'figures'/(k+'_detail.png'))
            if changed:
                x,y={'10':(468,384),'15':(200,602)}[k]
                detail.stdin.write(strip([v[y:y+400,x:x+300] for v in [a,prior,d]],['原模型','硬边保护','柔和修正 + 背景']).tobytes())
            counts.append(int((abs(d.astype('i2')-b).max(2)>5).sum()))
            if i==12: mid=d
            if i==24: Image.fromarray(d).save(ROOT/'figures'/(k+'_final.png'))
            if i==24:
                stats['return_MAE']=float(abs(mid.astype('f')-d).mean())
                for name,val in [('points_only',b),('background_only',c),('combined',d),('without_guard',bg)]:
                    stats[name]=evaluate(ref,a,val,valid)
                strip([ref,a,b,d],['原照','原模型','仅前景修正','联合']).save(ROOT/'figures'/(k+'_center.png'))
            top=strip([a,b],['原模型','仅前景修正' if changed else '清理未启用（保留原模型）'])
            bottom=strip([c,d],['仅背景补偿 D','联合 + 暗部边界保护'])
            sheet=Image.new('RGB',(1544,2120))
            sheet.paste(top);sheet.paste(bottom,(0,1060))
            if i in (6,18):sheet.save(ROOT/'figures'/(k+'_'+str(i)+'.png'))
            enc.stdin.write(sheet.tobytes())
    finally:
        if changed:
            detail.stdin.close()
            assert detail.wait()==0
        enc.stdin.close()
        assert enc.wait()==0
    stats['bg_changed_mean']=float(np.mean(counts))
    (ROOT/'data'/(k+'_results.json')).write_text(json.dumps(stats,indent=2))
    print(k,changed,stats['return_MAE'],stats['combined']['dark'],flush=True)
if __name__=='__main__':
    caps=json.loads((ROOT/'data/raw.json').read_text())['captures']
    for k in samples:run(k,caps)
