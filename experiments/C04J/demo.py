from baseline import *
def new():
    draw=make('4')
    proxy=PlyDepthAnisoProxy('4')
    z0=tensor(np.load('data/z.npy'))
    door=np.load('data/door.npz')
    mat=tensor(door['rgb'])
    valid=tensor(door['valid'])
    fg=((z0<2.35)&(z0>.1)).float()
    # Restrict to source subject and a seam margin of a few pixels.
    region=box(expand(box(fg,3),23),8)

    y,x=torch.meshgrid(torch.arange(768,device=mat.device),torch.arange(576,device=mat.device),indexing='ij')
    valid*=((x>399+((y-158)*.63).clamp(0,29)+((y-240)*.13).clamp(0,14))|((y<180)&(x>390)&(mat.amin(2)>.60))).float()
    conf=valid*smooth(box(valid,5)/.98)
    conf*=smooth((y-68)/10)*smooth((370-y)/24)*smooth((458-x)/8)
    # Low-frequency wall and door continuation only for this annotated scene.
    wall=mat[120:148,386:398].mean((0,1))
    panel=mat[290:308,444:452].mean((0,1))
    right=mat[212:250,426:432].mean((0,1))

    trim=mat[152:160].mean(0)[None].expand_as(mat)
    door=torch.lerp(trim,panel,smooth((x-416)/9)[...,None])
    fallback=torch.lerp(wall,door,(smooth((x-402)/4)*smooth((y-128)/14))[...,None])
    gap=smooth((x-302)/22)*smooth((450-x)/16)*smooth((y-70)/12)*smooth((357-y)/62)
    gap*=1-smooth((x-394)/11)*(1-smooth((y-136)/16))
    f0=384/np.tan(np.radians(59.96/2))
    def process(row):
        p=row['pose']
        old=draw(row)[1]
        a=rgb(old)
        pos,r,u,f=camera_basis_t(p)
        ray=f+((x-287.5)/f0)[...,None]*r-((y-383.5)/f0)[...,None]*u
        t=(5.85-pos[2])/ray[...,2]
        sx=287.5-f0*(pos[0]+t*ray[...,0])/5.85
        sy=383.5-f0*(pos[1]+t*ray[...,1])/5.85
        grid=torch.stack([(sx+.5)/288-1,(sy+.5)/384-1],2)
        def project(v):
            return F.grid_sample(v.permute(2,0,1)[None],grid[None],align_corners=False)[0].permute(1,2,0)
        z=tensor(proxy.render_maps(p,576,768,False)['z_near'])
        near=(z<3.65)&(z>.05)
        near=box(near.float(),2)>.35
        protect=expand(near.float(),2)
        protect=torch.maximum(protect,expand((a.amax(2)<.18).float(),1))
        protect=box(protect,1)
        live=project(torch.cat([mat*conf[...,None],conf[...,None],fg[...,None]],2))
        color=live[...,:3]/live[...,3].clamp_min(.001)[...,None]
        wt=live[...,3]*smooth(box(live[...,3],3)/.95)*(1-protect)*smooth((x-sx)/9)
        low=project(torch.cat([fallback*gap[...,None],gap[...,None]],2))
        fw=low[...,3]*(1-protect)*smooth((x-sx-8)/18)
        fw*=smooth((x-388)/20)
        wt*=1-near.float()
        fw*=1-near.float()
        out=byte(torch.lerp(torch.lerp(a,low[...,:3]/low[...,3:].clamp_min(.001),fw[...,None]),color,wt[...,None]))
        mask=wt>.2
        assert not (mask&near).any()
        assert np.array_equal(old[~(wt+fw>0).cpu().numpy()],out[~(wt+fw>0).cpu().numpy()])
        hidden=mask&(live[...,4]>.8)
        assert np.array_equal(old[near.cpu().numpy()],out[near.cpu().numpy()])
        return old,out,mask.cpu().numpy(),int(hidden.sum()),((fw*(1-wt)>.2)&~mask).cpu().numpy()
    return process
caps=json.loads(Path('data/poses.json').read_text())['captures']
if __name__=='__main__':
    proc=new()
    for i in [16,81,146,178]:
        a,b,m,n,l=proc(caps[i]); c=b.copy();c[l]=[245,185,65];c[m]=[20,210,165]
        print(i,n,m.sum())
        strip([v[50:390,315:535] for v in [a,b,c]],['原方案','新方案','补入范围']).save(f'figures/check{i}.png')



