from renderer import *
from PIL import Image
def synthetic():
    # A blue background and red foreground move into the same pixel.
    i=T.tensor([0,0],device=DEV)
    z=T.tensor([1.,5.],device=DEV)
    c=T.tensor([[1.,0,0],[0.,0,1]],device=DEV)
    def red(t,mode):
        return resolve(i,T.tensor([t,1.],device=DEV),z,c,1,mode)[0][0,0].item()
    assert red(1e-6,'hard')>.99 and red(1e-6,'soft')<.0001
    curve=np.array([red(t,'soft') for t in np.linspace(0,1,101).tolist()])
    assert curve[-1]>.999 and curve[0]==0 and np.diff(curve).min()>-1e-5
    assert np.diff(curve).max()<.08
    print('overlap max step',np.diff(curve).max())
    # Constant-depth plane: 0.25 pixel bilinear translation.
    idx=T.tensor([0,1,1,2],device=DEV)
    out,m=resolve(idx,T.tensor([.75,.25,.75,.25],device=DEV),T.ones(4,device=DEV),c.repeat_interleave(2,0),3)
    assert abs(out[1,0].item()-.25)<1e-6
    field=T.ones(23,53,4,device=DEV)
    m=T.ones(23,53,device=DEV)
    m[:,24:29]=0
    field[:,24:29]=0
    result,left=extend(field,m)
    assert result.min()>.999 and left.max()<.001
    assert extend(field,m*0)[1].min()==1
    print('synthetic PASS')
def main(folder):
    synthetic()
    with open(folder/'ablation.csv','w',newline='') as f:
        log=csv.writer(f)
        log.writerow(['id','old_center','hard_center','soft_no_fill','soft_fill','old_nearby','new_nearby','old_zero_mae','new_zero_mae'])
        for row in rows():
            if row['variant']!='M2': continue
            s=sample(row['sample_id'])
            r=Renderer(s)
            c=s['crop']
            ref=B.to_u8(s['rgb_pre'][c['y0']:c['y1'],c['x0']:c['x1']])
            def old(t):
                p=B.orbit_pose_about(np.asarray(s['anchor']['anchor_world']),t)
                res=B.render_method('P1',s['rgb_pre'],s['z'],s['geom'],p,B.DEFAULT_PARAMS)
                return B.to_u8(B.crop_result(res,c)['rgb'])
            def mae(a,b): return np.abs(a.astype('i2')-b).mean()
            plan=B.make_frame_plan(float(row['theta_max_deg']))
            def diff(fn,i): return mae(fn(plan[i]['theta_deg']),fn(plan[i+1]['theta_deg']))
            zero,stats=r.frame(0.)
            assert np.array_equal(zero,ref) and not stats.any()
            values=[diff(old,44),diff(lambda a:r.frame(a,'hard',False)[0],44),diff(lambda a:r.frame(a,'soft',False)[0],44),diff(lambda a:r.frame(a)[0],44),diff(old,42),diff(lambda a:r.frame(a)[0],42),mae(old(0.),ref),mae(zero,ref)]
            print(row['video_id'],np.round(values,4),flush=True)
            assert values[3]<values[0] and values[2]<values[1]
            log.writerow([row['video_id'],*values])
if __name__=='__main__': main(OUT/sys.argv[1])
