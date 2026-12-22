from test_c04c import make_synthetic_scene, mask_and_synthesize_inputs, repair_frame, np
from c04c_repair import extract_matte_linear, SRC_UNREPAIRED
from c04c_common import linear_to_srgb_t

# sRGB 50% gray foreground with 50% coverage.
black=np.array([[[64,64,64]]],np.uint8)
mag=np.array([[[191,64,191]]],np.uint8)
_,premul,a,_=extract_matte_linear(black,black,mag,'srgb')
assert abs(float(linear_to_srgb_t(premul/a[...,None]).mean())-.5)<.005

gt,z,*_=make_synthetic_scene()
h,w=z.shape
def run(hole):
    raw,blk,mag=mask_and_synthesize_inputs(gt,hole)
    dm=dict(z_near=np.where(hole,0,z),aniso_max=np.ones_like(z),proj_rad=np.ones_like(z))
    res=repair_frame('P3',raw,blk,mag,{},w,h,True,dm,blend_space='srgb')
    assert np.array_equal(res['rgb_u8'][~hole],gt[~hole])
    return res,raw

hole=np.zeros((h,w),bool)
hole[50:190,175:199]=True
res,_=run(hole)
mae=np.abs(res['rgb_u8'][hole].astype(float)-gt[hole]).mean()
assert mae<12,mae

hole[:]=False
hole[:,-55:]=True
res,raw=run(hole)
unknown=res['source_map']==SRC_UNREPAIRED
assert unknown.any() and np.array_equal(res['rgb_u8'][unknown],raw[unknown])
edge=unknown[:,1:] & ~unknown[:,:-1] & hole[:,:-1]
step=np.abs(res['rgb_u8'][:,1:].astype(float)-res['rgb_u8'][:,:-1])[edge].max()
assert step<=4,step
print('PASS: matte, wide gap MAE',mae,'max rejected-edge step',step)
