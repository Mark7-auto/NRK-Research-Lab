from pathlib import Path
import numpy as np,cv2,json,sys
from scipy.spatial.transform import Rotation
import pycolmap as pc
train=Path('high/train')
def calibration():
    root=Path('dataset')
    camfile=next(root.rglob('cameras.txt'))
    cameras={}
    for line in camfile.read_text().splitlines():
        if not line.strip() or line.startswith('#'):continue
        i,model,w,h,*pars=line.split()
        assert model=='PINHOLE',model
        fx,fy,x,y=map(float,pars)
        cameras[int(i)]=(int(w),int(h),np.array([[fx,0,x],[0,fy,y],[0,0,1.]]))
    lines=iter((camfile.parent/'images.txt').read_text().splitlines())
    rows={}
    for line in lines:
        if line.startswith('#') or not line.strip():continue
        i,qw,qx,qy,qz,tx,ty,tz,cam,name=line.split()
        next(lines,None)
        R=Rotation.from_quat(np.array([qx,qy,qz,qw],float)).as_matrix()
        c=-R.T@np.array([tx,ty,tz],float)
        w,h,K=cameras[int(cam)]
        p=next(root.rglob(Path(name).name))
        rows[p.name]=(p,w,h,K,R,c)
    assert len(rows)==26
    return [rows[s] for s in sorted(rows)]
def split():
    rows=calibration()
    hold=[4,10,16,22]
    names=[str(p) for p,*_ in rows]
    plan=dict(hold=hold,train=[i for i in range(26) if i not in hold],files=names)
    target=Path('high/split.json')
    if target.exists():assert json.loads(target.read_text())==plan
    target.write_text(json.dumps(plan,indent=2))
    train.mkdir(exist_ok=True)
    ks=[];rs=[];cs=[]
    for i,(p,w,h,K,R,C) in enumerate(rows):
        W,H=2880,round(h*2880/w)
        ks.append(np.diag([W/w,H/h,1])@K)
        rs.append(R);cs.append(C)
        if i in hold:continue
        a=cv2.imread(str(p),cv2.IMREAD_COLOR|cv2.IMREAD_IGNORE_ORIENTATION)
        assert a.shape[:2]==(h,w)
        cv2.imwrite(str(train/f'{i:02}.png'),cv2.resize(a,(W,H),interpolation=cv2.INTER_AREA))
    assert sorted(int(f.stem) for f in train.iterdir())==plan['train']
    np.savez('high/official.npz',K=ks,R=rs,C=cs)
def sfm():
    path=str(train.resolve())
    db='high/features.db'
    splitdata=json.loads(Path('high/split.json').read_text())
    ids=splitdata['train']
    official=np.load('high/official.npz')
    if not Path(db).exists():
        opts=pc.FeatureExtractionOptions(num_threads=6,max_image_size=2880)
        opts.sift.max_num_features=11500
        pc.extract_features(db,path,camera_mode=pc.CameraMode.PER_IMAGE,camera_model='PINHOLE',extraction_options=opts,device=pc.Device.cpu)
        database=pc.Database.open(db)
        for image in database.read_all_images():
            i=int(Path(image.name).stem)
            assert i in ids
            cam=database.read_camera(image.camera_id)
            K=official['K'][i]
            cam.params=np.array([K[0,0],K[1,1],K[0,2],K[1,2]])
            cam.has_prior_focal_length=True
            database.update_camera(cam)
        database.close()
        pc.match_exhaustive(db,matching_options=pc.FeatureMatchingOptions(num_threads=6,guided_matching=True),device=pc.Device.cpu)
    out=Path('high/sfm');out.mkdir(exist_ok=True)
    opt=pc.IncrementalPipelineOptions(min_model_size=5,num_threads=6,random_seed=42,ba_refine_focal_length=False,ba_refine_extra_params=False,ba_refine_principal_point=False)
    opt.mapper.abs_pose_min_num_inliers=16
    opt.mapper.abs_pose_min_inlier_ratio=.12
    opt.mapper.abs_pose_max_error=4
    opt.mapper.abs_pose_refine_focal_length=False
    maps=pc.incremental_mapping(db,path,str(out),options=opt)
    rec=max(maps.values(),key=lambda m:m.num_reg_images())
    raw={}
    for im in rec.images.values():
        raw[int(Path(im.name).stem)]=(np.asarray(im.projection_center()),im.cam_from_world().rotation.matrix())
    ids=sorted(raw)
    assert not set(ids)&set(splitdata['hold'])
    X=np.array([raw[i][0] for i in ids]);Y=official['C'][ids]
    A=X-X.mean(0);B=Y-Y.mean(0)
    u,s,v=np.linalg.svd(A.T@B)
    M=np.eye(3);M[2,2]=np.sign(np.linalg.det(u@v))
    Q=u@M@v
    scale=np.sum((A@Q)*B)/np.sum(A*A)
    fitted=scale*A@Q+Y.mean(0)
    R=official['R'].copy();C=official['C'].copy()
    C[ids]=fitted;R[ids]=np.stack([raw[i][1]@Q for i in ids])
    dt=np.linalg.norm(fitted-Y,axis=1)
    dr=np.rad2deg(Rotation.from_matrix(R[ids]@official['R'][ids].transpose(0,2,1)).magnitude())
    info=dict(ids=ids,translation=dt.tolist(),degrees=dr.tolist(),points=rec.num_points3D(),reproj=float(rec.compute_mean_reprojection_error()))
    print(info)
    Path('high/alignment.json').write_text(json.dumps(info,indent=2))
    np.savez('high/estimated.npz',K=official['K'],C=C,R=R)
if __name__=='__main__':

    split()
    sfm()


