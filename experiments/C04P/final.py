from build import *
def surface(name,front,step=1):
 rgb=read('../C04_river_gallery/renders/sprint_0__p0.png')[:,:,::-1].astype('f')/255
 h,w=rgb.shape[:2];Y,X=np.mgrid[:h,:w].astype('f')
 v=ramp((80-z[0])/24)
 def depth(s):return cv2.resize(blur(v/z[0],s)/blur(v,s).clip(.001),(w,h))
 inv=depth(19)*.3+depth(44)*.7
 zz=cv2.resize(z[0],(w,h))
 sel=ramp((.48-X/w)/.13)*ramp((.61-Y/h)/.11)*ramp((58-zz)/19)
 y,x=np.where((sel>.035)&(X%step==0)&(Y%step==0))
 q=np.zeros((len(x),14),'f')
 f=16567.045*h/8192
 dist=(.977 if front else 1.12)/inv[y,x].clip(.01)
 q[:,0]=(x+.5-w/2)*dist/f
 q[:,1]=(y+.5-h/2)*dist/f
 q[:,2]=dist
 q[:,3:6]=(np.clip(rgb[y,x]+.32*(rgb[y,x]-blur(rgb,1.45)[y,x]),0,1)-.5)/.28209479
 q[:,7:10]=np.log(dist[:,None]*step*1.32/f)
 q[:,10]=1
 opacity=.97*sel[y,x]
 q[:,6]=np.log(opacity/(1-opacity))
 bg=np.concatenate([a.reshape(-1,14),q])
 head=data[:i].replace(b'element vertex 1179648',f'element vertex {len(bg)}'.encode())
 Path(f'models/{name}.ply').write_bytes(head+bg.astype('<f4').tobytes()+data[i+n*56:])
 print(name,len(bg))

surface('final',False,2)
