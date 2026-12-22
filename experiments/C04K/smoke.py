from stereo import *
import pycolmap as pc
path=Path('probe/small');path.mkdir(exist_ok=True)
for p in Path('probe/office').rglob('*.JPG'):
    a=cv2.imread(str(p))
    a=cv2.resize(a,(800,536),interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(path/p.name),a)
db='probe/test.db'
if not Path(db).exists():
    pc.extract_features(db,str(path.resolve()),camera_mode=pc.CameraMode.PER_IMAGE,camera_model='PINHOLE',extraction_options=pc.FeatureExtractionOptions(num_threads=3),device=pc.Device.cpu)
    database=pc.Database.open(db)
    for img in database.read_all_images():
        c=database.read_camera(img.camera_id)
        c.has_prior_focal_length=True
        database.update_camera(c)
    database.close()
    pc.match_exhaustive(db,matching_options=pc.FeatureMatchingOptions(num_threads=4),device=pc.Device.cpu)
cam=Cameras.__new__(Cameras)
cam.h,cam.w=268,400
cam.gray={i:T(cv2.resize(cv2.imread(str(p),0),(400,268)))/255 for i,p in enumerate(path.glob('*.JPG'))}
cam.C=T([[0,0,0],[.1,0,0],[.2,0,0]])
cam.P=T([[340,0,200],[0,340,134],[0,0,1]]).repeat(3,1,1)
y,x=torch.meshgrid(torch.arange(cam.h,device=device),torch.arange(cam.w,device=device),indexing='ij')
cam.ray=torch.stack([x+.5,y+.5,torch.ones_like(x)],-1).reshape(-1,3)@torch.linalg.inv(cam.P).transpose(1,2)
cam.neighbors={0:[1,2],1:[0,2],2:[0,1]}
maps={i:cam.depth(i) for i in range(3)}
print(cam.consistent(0,maps).shape)
