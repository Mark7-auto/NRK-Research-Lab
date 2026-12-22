from scene import *
from scipy.spatial import cKDTree
def support(k,j,a,f,t):
 im,m=read(f'{k}_{j}') if j<3 else read(f'{k}_{j}',Path('.'))
 # Project measured source surfaces to the selected camera, retaining the nearest depth per pixel.
 p=a[0].reshape(-1,14)
 zz=p[:,2]-t
 x=np.rint(287.5+f*p[:,0]/zz.clip(.001)).astype(int)
 y=np.rint(383.5+f*p[:,1]/zz.clip(.001)).astype(int)
 ok=(zz>0)&(x>=0)&(x<576)&(y>=0)&(y<768)&(p[:,6]>-2)
 z=np.full(m.shape,np.inf,'f')
 np.minimum.at(z,(y[ok],x[ok]),p[ok,2])
 # A donor must be supported, near the hole and opaque in the rendered view.
 if j>=3:m=np.minimum(m,read(f'{k}R_{j}',Path('.'))[1])
 seed=(m>.18).astype('uint8')
 dist=cv2.distanceTransform(1-seed,cv2.DIST_L2,5)
 donor=np.argwhere((dist<32)&(m<.035)&np.isfinite(z))
 query=np.argwhere(dist<1.5)
 if not len(query) or not len(donor):return np.empty((0,14),'f')
 d,idx=cKDTree(donor).query(query,k=min(80,len(donor)))
 y,x=donor[idx].transpose(2,0,1)
 zd=z[y,x]
 # Stay behind the near silhouette. Reject colors on surfaces at a different depth.
 far=np.percentile(zd,80,axis=1)
 same=np.abs(np.log(zd/far[:,None]))<.065
 colors=im[y,x,::-1].astype('f')
 w=same*np.exp(-(d-d[:,0:1])/3.)
 mid=(colors*w[:,:,None]).sum(1)/w.sum(1).clip(.001)[:,None]
 error=np.abs(colors-mid[:,None,:]).max(2)
 w*=np.exp(-error/28.)
 rgb=(colors*w[:,:,None]).sum(1)/w.sum(1).clip(.001)[:,None]
 valid=(d[:,0]<23)&(same.sum(1)>=5)&(w.sum(1)>.35)
 y,x=query[valid].T
 # Offset behind local surface; XY follows the original ray through this camera.
 znew=far[valid]*1.065
 rays=(znew-t)/f
 q=np.zeros((len(x),14),'f')
 q[:,0]=(x-287.5)*rays;q[:,1]=(y-383.5)*rays;q[:,2]=znew
 q[:,3:6]=(rgb[valid]/255-.5)/.28209479
 q[:,7:10]=np.log(rays[:,None]*.83)
 q[:,6]=np.where(seed[y,x],2.,-.9)
 q[:,10]=1
 return q
for k,z0 in samples.items():
 a,f,head,tail=raw(k)
 parts=[support(k,j,a,f,z0*u) for j,u in [(1,.40),(2,.58),(10,.20),(15,.30),(25,.50)]]
 q=np.vstack(parts)
 assert np.isfinite(q).all()
 n=a.size//14
 hdr=head.replace(b'element vertex 1179648',f'element vertex {n+len(q)}'.encode())
 assert hdr!=head
 path=Path(f'models/{k}S.ply')
 path.write_bytes(hdr+a.tobytes()+q.tobytes()+tail)
 assert path.read_bytes()[len(hdr):len(hdr)+a.nbytes]==a.tobytes()
 print(k,list(map(len,parts)))

