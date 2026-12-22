from clean import *
from c04c_common import SAMPLES
a,_=parse_ply_vertices_and_meta(SAMPLES['test_10_portrait']['ply'])
b,_=parse_ply_vertices_and_meta(ROOT/'data/portrait.ply')
for k in a.dtype.names:
    if k!='opacity':assert np.array_equal(a[k],b[k])
idx=np.flatnonzero(a['opacity']!=b['opacity'])
assert np.array_equal(idx,np.load(ROOT/'data/changes.npz')['idx'])
print('opacity changes',len(idx))
from plane import bundle
for s in ['base','L5','R5']:
    tag='repro_portrait_1264x805__'+s
    old=bundle(tag)[0]
    new=np.array(Image.open(ROOT/'renders'/(tag+'__p0.png')).convert('RGB'))
    diff=np.abs(new.astype(int)-old).max(2)
    y,x=np.where(diff>5)
    print(s,len(y),x.min(),x.max(),y.min(),y.max(), 'top', (diff[:300]>5).sum())
assert len(verify_input_ply_hashes())==5
