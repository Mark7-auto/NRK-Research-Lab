import os,sys,subprocess,time
from pathlib import Path
import cv2,numpy as np
def adb(*a):return subprocess.check_output(['E:/NRKDev/Sdk/platform-tools/adb.exe','-s','3B167H00A7100000',*a],timeout=15)
def focus():
 state=adb('shell','dumpsys window | grep mCurrentFocus')
 assert b'com.sharp.qnn' in state,state[:50]
def screen():
 focus()
 a=cv2.imdecode(np.frombuffer(adb('exec-out','screencap','-p'),np.uint8),1)
 assert a.shape==(3168,1440,3)
 return cv2.resize(a,(360,792),interpolation=cv2.INTER_AREA)
if __name__=='__main__':
 ref=cv2.imread('experiments/C04_river_gallery/renders/cruise_0__p0.png')
 templ=cv2.resize(ref[108:756],(114,114),interpolation=cv2.INTER_AREA)[6:-6,6:-6]
 anchor=screen()[57:93,10:335]
 assert anchor.std()>10
 for j in range(int(sys.argv[1])):
  im=screen()
  assert cv2.absdiff(im[57:93,10:335],anchor).mean()<3
  scores=cv2.matchTemplate(im[113:770],templ,cv2.TM_CCOEFF_NORMED)
  _,s,_,(x,y)=cv2.minMaxLoc(scores)
  print(j,round(s,3),x,y,flush=True)
  if s>.83 and min(abs(x-c) for c in [12,129,247])<8:
   cv2.imwrite('experiments/C04Q/device/candidate.png',im[y+113:y+215,x:x+102])
   print('candidate',4*(x+51),4*(y+164));break
  if j+1<int(sys.argv[1]):
   focus()
   adb('shell','input swipe 725 2510 725 910 870')
   time.sleep(.64)
