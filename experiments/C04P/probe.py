from model import *
models=['river','layer','smooth','hybrid']+sys.argv[1:]
def frame(k,j,t='sprint'):return read(f'renders/{k}_{t}_{j}__p0.png')
for k in models:
 print(k)
 for j in [0,60,84,105,119]:
  d=abs(frame(k,j).astype('f')-frame('river',j))
  t=alpha(f'{k}_sprint_{j}')[:410,:190]
  roi=frame(k,j)[:410,:190]
  print(j,(t>.25).sum(),round(float(t.mean()),4),round(float(d.mean()),3),round(float(cv2.Laplacian(roi,cv2.CV_32F).var())))
cv2.imwrite('figures/probe.png',np.hstack([frame(k,119)[:395,:210] for k in models]))
