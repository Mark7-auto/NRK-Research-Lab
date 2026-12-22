from auto import *
def local_sum(x,r=12):
    h,w=x.shape
    s=np.pad(x.astype(float),((r+1,r),(r+1,r))).cumsum(0).cumsum(1)
    t=r*2+1
    return s[t:,t:]+s[:-t,:-t]-s[t:,:-t]-s[:-t,t:]
def gate(k):
    d=np.load(ROOT/'data'/(k+'.npz'))
    if len(d['idx'])==0:
        np.save(ROOT/'data'/(k+'safe.npy'),d['idx'])
        return 0
    a,b=[frame(k+j+'_0').astype(float) for j in ['raw','auto']]
    ref=np.asarray(Image.open(ROOT/'figures'/(k+'_ref.png')))
    imp=(abs(a-ref)-abs(b-ref)).mean(2)
    bad=(imp<-5)
    dark=ref.max(2)<70
    good=local_sum(imp>8)
    harm=local_sum(bad)+3*local_sum(bad&dark)
    # Require consistent gradients within a surface. Guard dark pixels adjacent to a candidate.
    def rough(im):
        err=np.zeros(imp.shape)
        for ax in [0,1]:
            delta=ref.astype(float)-np.roll(ref.astype(float),1,ax)
            same=abs(delta).max(2)<16
            slope=im-np.roll(im,1,ax)
            err+=same*abs(slope-delta).mean(2)
        return err
    detail_gain=local_sum(rough(a)-rough(b))
    risk=local_sum(bad&dark,7)
    passed=(good>=32)&(good>4*harm)&(local_sum(imp)>625)&(risk==0)&(detail_gain>=-80)
    d=np.load(ROOT/'data'/(k+'.npz'))
    ok=passed[d['y'].astype(int),d['x'].astype(int)]
    idx=d['idx'][ok]
    if len(idx)<8:idx=idx[:0]
    src,path=files(k)
    v,m=parse_ply_vertices_and_meta(path)
    v['opacity'][idx]=-18
    data=path.read_bytes()
    start=data.index(b'\n',data.index(b'end_header'))+1
    out=ROOT/'data'/(k+'safe.ply')
    if len(idx):out.write_bytes(data[:start]+v.tobytes()+data[start+v.nbytes:])
    print(k,len(idx),out.stat().st_size if len(idx) else 0)
    np.save(ROOT/'data'/(k+'safe.npy'),idx)
    return len(idx)
if __name__=='__main__':
    (ROOT/'data/gate.json').write_text(json.dumps({k:gate(k) for k in samples}))

