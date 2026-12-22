import sys
from pathlib import Path
I=Path(__file__).resolve().parent
sys.path.insert(0,str(I.parent/'C04H'))
from repair import *
from plane import camera_basis_t
def read(tag):
    return tuple(np.array(Image.open(I/f/(tag+'__'+s+'.png')).convert('RGB')) for f,s in [('renders','p0'),('masks','blk'),('masks','mag')])
def make(k):
    caps=[f for f in json.loads(Path('data/poses.json').read_text())['captures'] if f['group']==k]
    SAMPLES[k]={'ply':I/'models'/('I'+k+'.ply')}
    center=caps[0]['pose']
    z=tensor(PlyDepthAnisoProxy(k).render_maps(center,576,768,False)['z_near'])
    layer=BackPlane(center,False,read(caps[0]['tag']),z)
    bank=tensor(np.load(f'data/{k}_bank.npz')['bank'])
    sides=json.loads(Path('data/gates.json').read_text())[k]
    h,w=768,576
    F0=384/np.tan(np.radians(center['fov']/2))
    side=next(i for i,row in enumerate(sides) if row['enable'])
    zs=(z.flip(1) if side else z)[:,3:29]
    zs=torch.where((zs>.05)&zs.isfinite(),zs,float('nan'))
    inv=1/torch.nanmedian(zs,1).values.nan_to_num(nan=layer.distance)
    inv=F.avg_pool1d(inv[None,None],49,1,24,count_include_pad=False)[0,0,:,None]
    # Switch to a rigid strip where relative depth slope is extreme.
    if float(abs(inv.diff(dim=0)).max()/inv.median())>.004:
        inv=inv.median().expand_as(inv)
    atlas=bank[side,:,:,:4].clone()
    atlas[...,3]=box(atlas[...,3],2)*smooth(atlas[...,3]/.4)
    atlas[...,:3]*=atlas[...,3:]
    def draw(row):
        p=row['pose']
        old=read(row['tag'])
        prev=combine(old,layer.render(p,old)[0])
        base=repair(layer,p,old,prev)[1]
        pos,r,u,f=camera_basis_t(p)
        ray=f+layer.x[...,None]*layer.tx*r+layer.y[...,None]*layer.ty*u
        d=(1/inv-pos[2])/ray[...,2]
        x=287.5-F0*(pos[0]+d*ray[...,0])*inv
        y=383.5-F0*(pos[1]+d*ray[...,1])*inv
        offset=575-x if side else x
        grid=torch.stack([(offset+64.5)*2/81-1,(y+.5)*2/h-1],2)
        hit=F.grid_sample(atlas.permute(2,0,1)[None],grid[None],align_corners=False)[0].permute(1,2,0)
        wt=hit[...,3]*smooth(-offset/6)*smooth((64+offset)/8)
        col=hit[...,:3]/hit[...,3:].clamp_min(.001)
        out=byte(torch.lerp(rgb(base),col,wt[...,None]))
        assert np.array_equal(base[wt.cpu().numpy()==0],out[wt.cpu().numpy()==0])
        return base,out,wt.cpu().numpy()
    n=len(caps)//2-1
    stats=[]
    def encoder(name,size):
        return subprocess.Popen([str(I.parents[1]/'tools/ffmpeg-win-x86_64-v7.1.exe'),'-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24','-s',size,'-r','16','-i','-','-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p','-crf','14','-movflags','+faststart',f'videos/{k}_{name}.mp4'],stdin=subprocess.PIPE)
    if n==48:
        pair=encoder('compare','1160x804')
        solo=encoder('orbit','576x768')
    best=-1
    for j in range(n+1):
        a,b=[draw(caps[i]) for i in [j,j+n+1]]
        counts=[int((v[2]>.25).sum()) for v in [a,b]]
        stats.append(counts)
        if j==0:first=[v[1] for v in [a,b]]
        if j==n:assert all(np.array_equal(x,y[1]) for x,y in zip(first,[a,b]))
        pic=strip([b[1],a[1]],['水平平移','绕锚点拍摄'])
        if j in [n//4,n*3//4]:pic.save(f'figures/{k}_{j}.png')
        if n==48 and j<n:
            pair.stdin.write(pic.tobytes())
            solo.stdin.write(a[1].tobytes())
        if max(counts)>best:
            best=max(counts)
            g=[a,b][int(np.argmax(counts))]
            bestid=[j,'orbit' if g is a else 'slide']
            vis=g[1].copy()
            vis[g[2]>.25]=[0,220,165]
            crop=slice(-112,None) if side else slice(0,112)
            strip([v[:,crop] for v in [g[0],g[1],vis]],['H 背景','实帧混合','补入位置']).save(f'figures/{k}_real.png')
            strip([g[0],g[1]],['H 背景','实帧混合']).save(f'figures/{k}_full.png')
    if n==48:
        for proc in (pair,solo):
            proc.stdin.close()
            assert proc.wait()==0
    Path(f'data/{k}_stats.json').write_text(json.dumps(dict(best=bestid,counts=stats)))
    print(k,bestid,np.max(stats,0),flush=True)
if __name__=='__main__':
    for k in ['4','14','17','10']:make(k)




