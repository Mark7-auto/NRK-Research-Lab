from show import *
cv2.setNumThreads(4)
def writer(name,w,h):
 ff=Path('../../tools/ffmpeg-win-x86_64-v7.1.exe').resolve()
 return subprocess.Popen([str(ff),'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}','-r','12','-i','-','-an','-c:v','libx264','-crf','13','-preset','veryfast','-pix_fmt','yuv420p','-movflags','+faststart',f'videos/{name}.mp4'],stdin=subprocess.PIPE)
def close(w):w.stdin.close();assert w.wait()==0
def label(i):
 return 'center' if i==0 else 'side' if i>=30 else 'fit' if i in [10,15,20,25,29] else 'between'
def check():
 poses=[[r['pose'] for r in json.loads(Path('data/poses_'+k+'.json').read_text())['captures']] for k in ('raw','B','R','S')]
 assert all(x==poses[0] and len(x)==128 for x in poses)
 for p in Path('videos').glob('*.mp4'):
  ff=Path('../../tools/ffmpeg-win-x86_64-v7.1.exe').resolve()
  decoded=subprocess.check_output([str(ff),'-v','error','-xerror','-i',p,'-vf','scale=48:64','-pix_fmt','rgb24','-f','rawvideo','-'])
  assert len(decoded)==48*64*3*(120 if p.stem=='compare' else 30)
 print('verified',len(list(Path('videos').glob('*.mp4'))))
if __name__=='__main__':
 result={};details=[];movie=writer('compare',1736,806)
 grid=np.indices((768,576),dtype='f')[::-1].transpose(1,2,0)
 for k in samples:
  solo=writer(k,576,768);stat=[];scores=[];prior=None;worst=-1
  for i in range(32):
   a,b,c=trip(k,i);d=read(f'{k}S_{i}',Path('.'))
   paths=[a,b,c,d]
   full=a[1]<.02
   changes=[int(((abs(im.astype('f')-a[0]).max(2)>8)&full).sum()) for im,m in paths]
   holes=[int((m>.25).sum()) for im,m in paths]
   stat.append(holes+changes)
   if i<30:
    solo.stdin.write(d[0].tobytes())
    movie.stdin.write(panel([a[0],b[0],d[0]],[names[k]+'  /  原模型','C04Q  /  原补偿','C04R  /  两轮补偿']).tobytes())
    if prior is not None:
     # One shared motion field. Use only visible pixels next to defects when fitting the flow.
     def luma(p):
      return cv2.inpaint(cv2.cvtColor(p[0],cv2.COLOR_BGR2GRAY),(p[1]>.12).astype('uint8'),3,cv2.INPAINT_TELEA)
     flow=cv2.calcOpticalFlowFarneback(luma(a),luma(prior[0]),None,.5,4,21,3,5,1.1,0)
     uv=grid+flow
     def warp(v):return cv2.remap(v,uv,None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
     band=(a[1]>.25)|(warp(prior[0][1])>.25)
     if band.any():
      scores.append([int(band.sum())]+[float(abs(warp(x[0]).astype('f')-y[0])[band].mean()) for x,y in zip(prior,paths)])
    prior=paths
   if label(i)=='between' and holes[1]>worst:
    worst=holes[1];idx=i
    sl=crop(peak(a[1]))
    detail=panel([cv2.resize(im[sl],(282,210),interpolation=cv2.INTER_CUBIC) for im,m in (a,b,d)],[names[k]+f' · {i} / 原模型','C04Q','C04R · 两轮'])
  close(solo); details.append(detail)
  groups={g:np.array([s for j,s in enumerate(stat) if label(j)==g]).sum(0).tolist() for g in ('fit','center','between','side')}
  e=np.array(scores)
  err=np.average(e[:,1:],axis=0,weights=e[:,0]).round(3).tolist()
  result[k]=dict(group=groups,temporal=err,per_frame=stat,detail=idx)
  print(k,groups['between'],groups['side'],err,flush=True)
 close(movie)
 Path('data/comparison.json').write_text(json.dumps(result,indent=2))
 cv2.imwrite('figures/compare.png',np.vstack(details))
 check()
