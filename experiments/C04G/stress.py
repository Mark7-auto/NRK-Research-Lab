from combine import *
def stress(k):
    caps=[f for f in json.loads((ROOT/'data/stress.json').read_text())['captures'] if f['sample']==k+'raw']
    assert len(caps)==4
    h,w=806,1264
    pose=caps[0]['pose']
    assert caps[0]['horizontalFov']
    SAMPLES[k]={'ply':files(k)[1]}
    proxy=PlyDepthAnisoProxy(k)
    layer=BackPlane(pose,True,bundle(caps[-1]['tag']),proxy.render_maps(pose,w,h,True)['z_near'])
    changed=len(np.load(ROOT/'data'/(k+'safe.npy')))
    if changed:
        surf=Surface(k,pose,frame(caps[-1]['tag']),True)
        SAMPLES['new']={'ply':ROOT/'data'/(k+'wide.ply')}
        new=PlyDepthAnisoProxy('new')
    for i in [1,2]:
        tag=caps[i]['tag']
        p=caps[i]['pose']
        old=bundle(tag)
        a=old[0]
        c=layer.render(p,old)[0]
        d=combine(old,c)
        if changed:
            im=bundle(tag.replace('raw','wide'))
            depth=torch.as_tensor(new.render_maps(p,w,h,True)['z_near'],device=surf.ref.device)
            weight=reference_weight(surf.ref.permute(2,0,1)[None],p,depth,a,im[0],True)
            temp=blend(d,combine(im,layer.render(p,im)[0]),weight)
            d,wt=surf.apply(p,temp)
            x,y={'10':(790,300),'15':(490,555)}[k]
            x+=round(surf.f*p['position']['x']/json.loads((ROOT/'data/depths.json').read_text())[k])
            x=min(w-360,max(0,x))
            y=min(y,h-400)
            strip([v[y:y+400,x:x+360] for v in [a,temp,d]],['原模型','硬边保护','柔和修正']).save(ROOT/'figures'/(k+'_stress_detail'+str(i)+'.png'))
        strip([a,c,d],['原模型','背景 D','联合']).save(ROOT/'figures'/(k+'_stress'+str(i)+'.png'))
        print(k,i,int((abs(c.astype('i2')-a).max(2)>5).sum()),int((abs(d.astype('i2')-a).max(2)>5).sum()))
for k in ['10','15','19','20']:stress(k)
