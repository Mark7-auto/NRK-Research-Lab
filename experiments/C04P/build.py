from model import *
def ramp(x):
 x=x.clip(0,1);return x*x*(3-2*x)
def blur(v,s):return cv2.GaussianBlur(v,(0,0),s)
def make(name,amount,extra,scale=0):
 g=a.copy()
 Y,X=np.mgrid[:768,:768].astype('f')
 mask=ramp((.495-X/768)/.105)*ramp((.606-Y/768)/.11)
 sel=mask*ramp((65-z[0])/20)
 # Average inverse depth on the bank; exclude the sky and distant shore.
 v=ramp((80-z[0])/24)
 def filt(s):return blur(v/z[0],s)/blur(v,s).clip(.001)
 inv=.32*filt(10)+.68*filt(32)
 for h in range(2):
  gate=sel*ramp((62-z[h])/20)
  m=gate*amount
  ratio=1/(1+m*((inv*z[h]).clip(.68,1.4)-1))
  g[h,:,:,:3]*=ratio[...,None]
  g[h,:,:,7:10]+=np.log(ratio*(1+scale*gate))[...,None]
 # Add a sparse second surface behind foliage. Colors from original RGB view.
 bg=g.reshape(-1,14)
 if extra:
  y,x=np.where((sel>.05)&(X%3==0)&(Y%3==0))
  q=g[0,y,x].copy()
  rgb=read('../C04_river_gallery/renders/sprint_0__p0.png')[:,:,::-1]
  rgb=cv2.resize(rgb.astype('f')/255,(768,768))
  q[:,3:6]=(blur(rgb,1.1)[y,x]-.5)/.28209479
  dist=np.maximum(q[:,2]*1.042,1.045/inv[y,x].clip(.01))
  q[:,:3]*=(dist/q[:,2])[:,None]
  q[:,7:10]=np.log(dist[:,None]*.00192)
  q[:,10:]=[1,0,0,0]
  opacity=.84*sel[y,x]
  q[:,6]=np.log(opacity/(1-opacity))
  bg=np.concatenate([bg,q])
 assert np.isposinf(bg[:,6]).sum()==1 and np.isfinite(np.delete(bg,6,axis=1)).all()
 assert np.array_equal(a[:,sel==0],g[:,sel==0])
 head=data[:i].replace(b'element vertex 1179648',f'element vertex {len(bg)}'.encode())
 Path(f'models/{name}.ply').write_bytes(head+bg.astype('<f4').tobytes()+data[i+n*56:])
 print(name,len(bg))
if __name__=='__main__':
 make('layer',0,True)
 make('smooth',.88,False,.035)
 make('hybrid',.70,True)
