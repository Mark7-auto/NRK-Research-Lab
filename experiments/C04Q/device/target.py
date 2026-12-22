from find import *
ref=cv2.imread('experiments/C04_river_gallery/renders/cruise_0__p0.png')
templ=cv2.resize(ref[108:756],(114,114),interpolation=cv2.INTER_AREA)[6:-6,6:-6]
for i in range(4):
 a=screen()
 _,s,_,(x,y)=cv2.minMaxLoc(cv2.matchTemplate(a[111:,129-117:114],templ,cv2.TM_CCOEFF_NORMED))
 print(s,y)
 if s>.89:
  cv2.imwrite('experiments/C04Q/device/target.png',a[111+y:213+y,12:114])
  focus()
  adb('shell','input tap 250 '+str(4*(111+y+51)))
  time.sleep(.8)
  state=adb('shell','uiautomator dump /data/local/tmp/nrk-spatial-q-ui.xml >/dev/null && cat /data/local/tmp/nrk-spatial-q-ui.xml')
  assert b'IMG20261212104619.heic' in state
  print('Matched IMG20261212104619.heic')
  focus()
  adb('shell','input tap 720 2438')
  break
 focus()
 adb('shell','input swipe 740 1720 740 1200 690')
 time.sleep(.45)
