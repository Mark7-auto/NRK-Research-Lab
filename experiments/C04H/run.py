from repair import *
def read(tag):
    return tuple(np.array(Image.open(H/f/(tag+'__'+s+'.png')).convert('RGB')) for f,s in [('renders','p0'),('masks','blk'),('masks','mag')])
def measure(a,b,mask):
    # Mean residual after local low-pass, in RGB levels.
    def high(x):
        c=rgb(x)
        return abs(c-avg(c,2)).mean(2).cpu().numpy()*255
    return [int(mask.sum())]+[round(float(high(x)[mask].mean()),3) if mask.any() else None for x in (a,b)]
def run(k,legacy=False):
    key=k+('_x' if legacy else '')
    caps=[f for f in json.loads(((ROOT/'data/stress.json') if legacy else H/'data/poses.json').read_text())['captures'] if f['group']==k and (not legacy or f['kind']=='raw')]
    pose=caps[0]['pose']
    get=bundle if legacy else read
    orig=get(caps[0]['tag'])
    h,w=orig[0].shape[:2]
    assert caps[0]['horizontalFov'] and caps[-1]['pose']==pose
    SAMPLES[k]={'ply':lab/'outputs/dimensity/test_02_macro.ply' if k=='02' else files(k)[1]}
    proxy=PlyDepthAnisoProxy(k)
    layer=BackPlane(pose,True,orig,proxy.render_maps(pose,w,h,True)['z_near'])
    patch=Patch(k,pose,orig[0],True) if k in ('10','15') else None
    if legacy and patch:
        SAMPLES['new']={'ply':ROOT/'data'/(k+'wide.ply')}
        new=PlyDepthAnisoProxy('new')
    if len(caps)>10:
        enc=subprocess.Popen([str(ROOT.parents[1]/'tools/ffmpeg-win-x86_64-v7.1.exe'),'-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24','-s','1736x612','-r','10','-i','-','-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p','-crf','14',str(H/'videos'/(key+'.mp4'))],stdin=subprocess.PIPE)
    stats=[]
    for i,f in enumerate(caps):
        p=f['pose']
        old=get(f['tag'])
        prev=combine(old,layer.render(p,old)[0])
        if legacy and patch:
            im=bundle(f['tag'].replace('raw','wide'))
            depth=tensor(new.render_maps(p,w,h,True)['z_near'])
            weight=reference_weight(patch.ref.permute(2,0,1)[None],p,depth,old[0],im[0],True)
            prev=blend(prev,combine(im,layer.render(p,im)[0]),weight)
            prev,_=patch.apply(p,prev)
        elif patch:prev=patch.paint(p,prev)
        before,after,mask=repair(layer,p,old,prev)
        t=trans(rgb(old[1]),rgb(old[2]))
        region=((box(t,12)>.06)&(box(t,12)<.94)).cpu().numpy()
        dark=(before.max(2)<70)&(mask==0)
        delta=abs(after.astype(int)-before)
        stat=dict(tag=f['tag'],rim=measure(prev,after,region),darkMax=int(delta[dark].max(initial=0)),bg=int((mask>.5).sum()))
        if not i:first=after
        if i==len(caps)-1:
            stat['return']=float(abs(after.astype('f')-first).mean())
        stats.append(stat)
        pic=strip([prev,after],['G 参考' if legacy else '原补偿 + 同一前景','H 背景与轮廓'])
        if len(caps)>10 and i<32:enc.stdin.write(pic.tobytes())
        if i in ([0,4,8,12,20,24,28] if len(caps)>10 else [1,2,3,4]):
            pic.save(H/'figures'/f'{key}_{i}.png')
            Image.fromarray(after).save(H/'data'/f'{key}_{i}.png')
            if k in ('10','19','15'):Image.fromarray(before).save(H/'data'/f'{key}_{i}_noaa.png')
    if len(caps)>10:
        enc.stdin.close()
        assert enc.wait()==0
    (H/'data'/(key+'.json')).write_text(json.dumps(stats,indent=2))
    print(key,stats[1],stats[-1]['return'],flush=True)
if __name__=='__main__':
    for k in ['19','10','15','20']:run(k,True)
    for k in ['10','19','L1','L2','L3','02','20','15']:run(k)

