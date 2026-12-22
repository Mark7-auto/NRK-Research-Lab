from scene import *
from scipy.spatial import cKDTree
old=Path('../C04R')
fit=[10,15,20,25,29]
farfit=[34,39,43]
def view(k,j,s=''):
 return read(f'{k}{s}_{j}',old if j<30 and s not in ('T','U') else Path('.'))

def support(k,j,a,f,t):
 im,m=view(k,j)
 p=a[0].reshape(-1,14)
 zz=p[:,2]-t
 x=np.rint(287.5+f*p[:,0]/zz.clip(.001)).astype(int)
 y=np.rint(383.5+f*p[:,1]/zz.clip(.001)).astype(int)
 ok=(zz>0)&(x>=0)&(x<576)&(y>=0)&(y<768)&(p[:,6]>-2)
 z=np.full(m.shape,np.inf,'f')
 np.minimum.at(z,(y[ok],x[ok]),p[ok,2])
 remainder=np.minimum(m,view(k,j,'R')[1]) if j in [10,15,25] else m
 seed=(remainder>.17).astype('uint8')
 dist=cv2.distanceTransform(1-seed,cv2.DIST_L2,5)
 donor=np.argwhere((dist<38)&(m<.035)&np.isfinite(z))
 query=np.argwhere((dist<1.5)&(m>.02))
 if not len(query) or len(donor)<8:return np.empty((0,14),'f')
 d,idx=cKDTree(donor).query(query,k=min(96,len(donor)))
 y,x=donor[idx].transpose(2,0,1)
 zd=z[y,x]
 # Select a supported far mode, then lock each donor to that layer.
 far=np.percentile(zd,80,axis=1)
 same=np.abs(np.log(zd/far[:,None]))<.047
 w=same*np.exp(-d/5)
 base=im[:,:,::-1].astype('f')
 colors=base[y,x]
 def mean(w):return (colors*w[:,:,None]).sum(1)/w.sum(1).clip(1e-6)[:,None]
 mid=mean(w)
 err=abs(colors-mid[:,None]).max(2)
 w*=np.exp(-err/27)
 rgb=mean(w)
 # Vote for a common texture displacement within each 5x5 target tile.
 # A displaced pixel may only copy a measured opaque sample on its own layer.
 tile=(query[:,0]//5)*120+query[:,1]//5
 u,inv=np.unique(tile,return_inverse=True)
 offset=(y-query[:,0,None])*128+(x-query[:,1,None])
 vote=inv[:,None]*16384+offset+8192
 votes=np.bincount(vote.ravel(),weights=w.ravel())
 score=votes[vote]*same*np.exp(-err/42-d/20)
 best=np.arange(len(query)),score.argmax(1)
 delta=colors[best]-rgb
 mix=np.minimum(.75,score[best]*.55)*np.exp(-np.maximum(0,abs(delta).max(1)-22)/18)
 mix=np.minimum(1.,mix*1.4)
 rgb+=mix[:,None]*delta.clip(-45,45)
 valid=(d[:,0]<27)&(same.sum(1)>=5)&(w.sum(1)>.025)
 y,x=query[valid].T
 znew=far[valid]*(1.115 if j>29 else 1.065)
 rays=(znew-t)/f
 q=np.zeros((len(x),14),'f')
 q[:,0]=(x-287.5)*rays;q[:,1]=(y-383.5)*rays;q[:,2]=znew
 q[:,3:6]=(rgb[valid]/255-.5)/.28209479
 q[:,7:10]=np.log(rays[:,None]*(.77 if j>29 else .83))
 q[:,6]=np.where(seed[y,x],2.2,-1.4)
 q[:,10]=1
 return q
if __name__=='__main__':
 for k,z0 in samples.items():
  a,f,head,tail=raw(k)
  parts=[support(k,j,a,f,z0*j*.02) for j in fit+(farfit if k=='river' else [])]
  q=np.vstack(parts)
  assert np.isfinite(q).all()
  n=a.size//14
  hdr=head.replace(b'element vertex 1179648',f'element vertex {n+len(q)}'.encode())
  assert hdr!=head
  path=Path(f'models/{k}U.ply')
  path.write_bytes(hdr+a.tobytes()+q.tobytes()+tail)
  assert path.read_bytes()[len(hdr):len(hdr)+a.nbytes]==a.tobytes()
  print(k,list(map(len,parts)))


