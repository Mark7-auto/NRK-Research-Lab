from auto import *
def local_sum(x,r=12):
    h,w=x.shape
    s=np.pad(x.astype(float),((r+1,r),(r+1,r))).cumsum(0).cumsum(1)
    t=r*2+1
    return s[t:,t:]+s[:-t,:-t]-s[t:,:-t]-s[:-t,t:]
def gate(k):
    a,b=[frame(k+j+'_0').astype(float) for j in ['raw','auto']]
    ref=np.asarray(Image.open(ROOT/'figures'/(k+'_ref.png')))
    imp=(abs(a-ref)-abs(b-ref)).mean(2)
    bad=(imp<-5)
    dark=ref.max(2)<70
    good=local_sum(imp>8)
    harm=local_sum(bad)+3*local_sum(bad&dark)
    passed=(good>=32)&(good>4*harm)&(local_sum(imp)>625)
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
    out.write_bytes(data[:start]+v.tobytes()+data[start+v.nbytes:])
    print(k,len(idx),out.stat().st_size)
    np.save(ROOT/'data'/(k+'safe.npy'),idx)
    return len(idx)
if __name__=='__main__':
    (ROOT/'data/gate.json').write_text(json.dumps({k:gate(k) for k in samples}))
