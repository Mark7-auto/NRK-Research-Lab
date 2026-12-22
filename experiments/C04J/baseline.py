import sys
from pathlib import Path
I=Path(__file__).resolve().parent.parent/'C04I'
sys.path.insert(0,str(I.parent/'C04H'))
from repair import *
from plane import camera_basis_t
def read(tag):
    return tuple(np.array(Image.open((I if 'orbit' in tag else Path('.'))/f/(tag+'__'+s+'.png')).convert('RGB')) for f,s in [('renders','p0'),('masks','blk'),('masks','mag')])
def make(k):
    caps=[f for f in json.loads((I/'data/poses.json').read_text())['captures'] if f['group']==k]
    SAMPLES[k]={'ply':I/'models'/('I'+k+'.ply')}
    center=caps[0]['pose']
    z=tensor(PlyDepthAnisoProxy(k).render_maps(center,576,768,False)['z_near'])
    layer=BackPlane(center,False,read(caps[0]['tag']),z)
    bank=tensor(np.load(I/f'data/{k}_bank.npz')['bank'])
    sides=json.loads((I/'data/gates.json').read_text())[k]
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
    return draw

