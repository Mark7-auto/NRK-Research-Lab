from common import *
def frame(tag,kind='p0'):
    return np.asarray(Image.open(ROOT/('renders' if kind=='p0' else 'masks')/(tag+'__'+kind+'.png')).convert('RGB'))
def register(m,ref,pose):
    w,h=ref.size
    f=512/np.tan(np.radians(pose['fov']/2))
    s=m['intrinsic'][0]/f
    return ref.transform((768,1024),Image.Transform.AFFINE,(s,0,w/2-s*384,0,s,h/2-s*512),Image.Resampling.BICUBIC)
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def run(k):
    v,m,im,z,x,y,col=inputs(k)
    src,path=files(k)
    w,h=im.size
    cap=next(row for row in json.loads((ROOT/'data/raw.json').read_text())['captures'] if row['tag']==k+'raw_0')
    assert not cap['horizontalFov']
    ref=register(m,im,cap['pose'])
    ref.save(ROOT/'figures'/(k+'_ref.png'))
    raw=frame(k+'raw_0').astype(float)/255.
    alpha=1-(frame(k+'raw_0','mag')[:,:,0].astype(float)-frame(k+'raw_0','blk')[:,:,0])/255.
    r=np.asarray(ref)/255.
    f=512/np.tan(np.radians(cap['pose']['fov']/2))
    u=(x-w/2)*f/m['intrinsic'][0]+384
    t=(y-h/2)*f/m['intrinsic'][4]+512
    valid=(u>=4)&(t>=4)&(u<764)&(t<1020)&(z>.05)&np.isfinite(z)
    ix=u.astype(int).clip(0,767)
    iy=t.astype(int).clip(0,1023)
    # Require local registration support and a distinctly brighter original even
    # at the darkest nearby reference pixel. No subject, skin or ROI coordinates.
    luma=np.array([.299,.587,.114])
    low=np.asarray(ref.convert('L').filter(ImageFilter.MinFilter(5)))/255.
    lum=col@luma
    match=valid & (v['opacity']>1)&(abs(col-r[iy,ix]).mean(1)<.075)
    cell=iy//8*96+ix//8
    def total(a):return np.bincount(cell,weights=a,minlength=96*128)
    n=total(match)
    # Robust support depth ignores isolated near/far outliers in mixed cells.
    depth=z[match][np.lexsort((z[match],cell[match]))]
    def quantile(q):
        return depth[(n.cumsum()-n+(n-1).clip(0)*q).astype(int).clip(0,len(depth)-1)]
    median=quantile(.5)
    stable=(n>=6)&((quantile(.75)-quantile(.25))<.045*median)
    rel=median[cell]/z-1
    dark=low-(raw@luma)
    core=valid & stable[cell] & (rel>.002)&(rel<.16)&(lum<.32)&(low[iy,ix]-lum>.155)&(dark[iy,ix]>.085)&(alpha[iy,ix]>.9)
    # Limit expansion to nearby source-confirmed mismatches on the same side of the depth step.
    seeds=np.zeros_like(low,dtype=np.uint8)
    seeds[iy[core],ix[core]]=1
    close=np.asarray(Image.fromarray(seeds).filter(ImageFilter.MaxFilter(17)))[iy,ix]>0
    fringe=valid & close & stable[cell] & (rel>.005)&(rel<.16)&(lum<.25)&(r[iy,ix]@luma-lum>.105)
    # Propagate seeds only through contiguous, similar reference colors.
    # This avoids jumping directly across a hair/skin or fabric boundary.
    region=seeds.astype(bool)
    for _ in range(8):
        grow=region.copy()
        for axis in (0,1):
            for direction in (-1,1):
                neighbor=np.roll(region,direction,axis)
                diff=np.abs(np.roll(r,direction,axis)-r).max(2)
                grow |= neighbor & (diff<.067)
        region=grow
    pick=core|(fringe & region[iy,ix])
    # Guard the projected Gaussian footprint, not just its center.
    radius=np.exp(np.maximum.reduce([v['scale_'+str(j)] for j in range(3)]))*f/z
    pick &= (radius<12)&(low[iy,ix]>.25)
    for radius_min,window in [(2,7),(4,11),(7,15)]:
        floor=np.asarray(ref.convert('L').filter(ImageFilter.MinFilter(window)))/255.
        pick &= (radius<radius_min)|(floor[iy,ix]>.205)
    
    med=float(np.median(np.abs(raw-r).mean(2)[alpha>.97]))
    if med>.055 or pick.mean()>.006:raise ValueError((k,med,pick.sum()))
    v['opacity'][pick]=-18
    data=path.read_bytes()
    start=data.index(b'\n',data.index(b'end_header'))+1
    out=ROOT/'data'/(k+'auto.ply')
    out.write_bytes(data[:start]+v.tobytes()+data[start+v.nbytes:])
    np.savez(ROOT/'data'/(k+'.npz'),idx=np.flatnonzero(pick),x=u[pick],y=t[pick],core=core[pick])
    print(k,'core',core.sum(),'total',pick.sum(),'reg',med,flush=True)
    return dict(photo=sha(src),model=sha(path),edited=sha(out),n=int(pick.sum()),median=med)
if __name__=='__main__':
    report={k:run(k) for k in samples}
    (ROOT/'data/changes.json').write_text(json.dumps(report,indent=2))
