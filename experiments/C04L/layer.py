from atlas import L,J,cv2
import os,sys
os.chdir(J)
sys.path.insert(0,str(J))
from demo import *
from videos import ff
def camera():
    prev=new()
    proxy=PlyDepthAnisoProxy('4')
    d=np.load(L/'data/atlas.npz')
    mat=rgb(d['color'])
    source=tensor(d['source'])
    z0=tensor(np.load('data/z.npy'))
    y,x=torch.meshgrid(torch.arange(768,device=mat.device),torch.arange(576,device=mat.device),indexing='ij')
    fade=smooth((x-320)/16)*smooth((467-x)/16)*smooth((y-60)/19)*smooth((355-y)/55)
    fade*=1-smooth((y-284)/68)*smooth((417-x)/15)
    # Restrict the unobserved left hand side to the wall behind the head.
    fade*=1-smooth((y-134)/35)*smooth((380-x)/18)
    alpha=fade*(source>0)
    pack=torch.cat([mat*alpha[...,None],alpha[...,None],(source==2)[...,None].float(),(source==3)[...,None].float(),(source==4)[...,None].float(),((z0<2.35)&(z0>.05))[...,None].float()],2)
    def run(row):
        a,j,*_=prev(row)
        p=row['pose']
        pos,r,u,f=camera_basis_t(p)
        f0=384/np.tan(np.radians(p['fov']/2))
        ray=f+((x-287.5)/f0)[...,None]*r-((y-383.5)/f0)[...,None]*u
        dist=(5.85-pos[2])/ray[...,2]
        sx=287.5-f0*(pos[0]+dist*ray[...,0])/5.85
        sy=383.5-f0*(pos[1]+dist*ray[...,1])/5.85
        grid=torch.stack([(sx+.5)/288-1,(sy+.5)/384-1],2)
        hit=F.grid_sample(pack.permute(2,0,1)[None],grid[None],align_corners=False)[0].permute(1,2,0)
        z=tensor(proxy.render_maps(p,576,768,False)['z_near'])
        # Do not classify dark material as missing. A patch requires both motion and an exposed far ray.
        near=box(((z>.05)&(z<2.18)).float(),2)>.35
        middle=box(((z>.05)&(z<3.65)).float(),4)
        near |= middle>.58
        # In the annotated sleeve corridor keep dense foreground or pixels abutting dark cloth.
        sleeve=(y>236)&(y<330)&(x>421)&(x<503)
        cloth=expand((rgb(a).amax(2)<.235).float(),3)
        near &= (~sleeve)|(cloth>0)|(middle>.77)
        middle=torch.where(sleeve&(cloth==0),smooth((middle-.53)/.26),middle)
        dark=rgb(a).amax(2)<.18
        protect=near|dark
        guard=torch.maximum(box(protect.float(),1),smooth((middle-.32)/.26))
        # The opposing view reveals only the plain wall. Exclude shelf geometry.
        right=smooth((x-sx)/16)
        left=smooth((sx-x)/18)*smooth((sx-328)/18)*smooth((394-sx)/24)*smooth((154-sy)/20)
        wt=hit[...,3]*(1-guard)*(~protect).float()*(right+left)
        col=hit[...,:3]/hit[...,3:4].clamp_min(.001)
        out=byte(torch.lerp(rgb(a),col,wt[...,None]))
        assert np.array_equal(out[protect.cpu().numpy()],a[protect.cpu().numpy()])
        assert np.array_equal(out[wt.cpu().numpy()==0],a[wt.cpu().numpy()==0])
        mask=wt>.25
        stats=[int(mask.sum()),*[int((mask&(hit[...,i]>.5)).sum()) for i in (4,5,6,7)],int((mask&(hit[...,4]>.5)&(hit[...,7]>.5)).sum())]
        return a,j,out,stats,wt.cpu().numpy()
    return run
rows=json.loads(Path('data/adaptive.json').read_text())['captures']+caps
if __name__=='__main__':
    proc=camera()
    for i in [16,48,146,211]:
        a,j,out,stats,_=proc(rows[i]);print(i,stats)
        strip([v[40:400,278:566] for v in [a,j,out]],['原模型与外缘补偿','C04J','C04L']).save(L/f'figures/sample{i}.png')



