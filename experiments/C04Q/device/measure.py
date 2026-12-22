import cv2,numpy as np,json
def load(k):return cv2.imread(k+'.png')
def err(a,b):return round(float(np.abs(load(a)[95:455,:330].astype(float)-load(b)[95:455,:330]).mean()),5)
pairs=[('low0','low1'),('low0','low2'),('idle0','idle1'),('push','frozen')]+[('auto'+str(i),'auto'+str(i+1)) for i in range(3)]
r={a+'_'+b:err(a,b) for a,b in pairs}
print(r)
open('device_metrics.json','w').write(json.dumps(r))
cv2.imwrite('auto.png',np.hstack([cv2.resize(load('auto'+str(i))[40:742],(198,386),interpolation=cv2.INTER_AREA) for i in range(4)]))
