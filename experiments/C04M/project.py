from prepare import *
import os,importlib.util
from baseline import tensor,torch,rgb,F,box,smooth,camera_basis_t,byte
import baseline
def init(k):
    os.chdir(J if k=='4' else I)
    draw=baseline.make(k)
    proxy=PlyDepthAnisoProxy(k)
    data=np.load(M/f'data/{k}_safe.npz')
    center=tensor(np.load(M/f'data/z{k}.npy'))
    colors=rgb(data['color'])
    wt=tensor(data['wt'])
    layers=torch.cat([colors*wt[...,None],wt[...,None],(center[None]/tensor(data['depth'])[:,None,None])[...,None]],3).permute(0,3,1,2)
    depths=tensor(data['depth'])[:,None,None]
    y,x=torch.meshgrid(torch.arange(768,device=wt.device),torch.arange(576,device=wt.device),indexing='ij')
    def process(row):
        a=draw(row)[1]
        p=row['pose']
        pos,r,u,f=camera_basis_t(p)
        focal=384/np.tan(np.radians(p['fov']/2))
        ray=f+((x-287.5)/focal)[...,None]*r-((y-383.5)/focal)[...,None]*u
        dist=(depths-pos[2])/ray[...,2]
        sx=287.5-focal*(pos[0]+dist*ray[...,0])/depths
        sy=383.5-focal*(pos[1]+dist*ray[...,1])/depths
        grid=torch.stack([(sx+.5)/288-1,(sy+.5)/384-1],3)
        hits=F.grid_sample(layers,grid,align_corners=False).permute(0,2,3,1)
        z=tensor(proxy.render_maps(p,576,768,False)['z_near'])
        base=rgb(a);out=base.clone()
        dark=base.amax(2)<.20
        alpha=torch.zeros_like(z)
        for i in range(len(depths)):
            col=hits[i,:,:,:3]/hits[i,:,:,3:4].clamp_min(.001)
            zfg=hits[i,:,:,4]*depths[i]
            # Require occlusion release relative to BOTH the source foreground and projected background.
            near=(z>.05)&(z<torch.maximum(zfg*1.12,dist[i]*.74))
            guard=box(near.float(),2)
            visible=(guard<.48)&~dark&~near
            motion=abs(x-sx[i])+abs(y-sy[i])
            w=hits[i,:,:,3]*visible*smooth((.48-guard)/.38)*smooth(motion/9)
            out=torch.lerp(out,col,w[...,None])
            alpha=torch.maximum(alpha,w)
        b=byte(out)
        assert np.array_equal(b[(dark|(alpha==0)).cpu().numpy()],a[(dark|(alpha==0)).cpu().numpy()])
        return a,b,alpha.cpu().numpy()
    return process
def rows(k):
    if k=='4':return json.loads((J/'data/adaptive.json').read_text())['captures']+json.loads((J/'data/poses.json').read_text())['captures']
    return [r for r in info if r['kind']=='orbit' and r['group']==k]
if __name__=='__main__':
    for k in sys.argv[1:] or ids:
        run=init(k);series=rows(k)
        for j in ([16,48,146,211] if k=='4' else [len(series)//4,3*(len(series)//4)]):
            a,b,w=run(series[j]);print(k,j,(w>.25).sum(),flush=True)
            c=b.copy();c[w>.25]=[0,250,160]
            strip([v[40:430,220:560] if k=='4' else v for v in [a,b,c]],['原渲染含外缘补偿','自动分层','实际补入']).save(M/f'figures/{k}_{j}.png')
        os.chdir(M)

