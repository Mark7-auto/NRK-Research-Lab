from find import *
D=Path(__file__).resolve().parent
for arg in sys.argv[1:]:
 if arg.startswith('wait:'):time.sleep(float(arg[5:]))
 elif arg.startswith('tap:') or arg.startswith('swipe:'):
  focus()
  op=arg.split(':')
  assert len(op) in [3,6] and all(x.isnumeric() for x in op[1:])
  adb('shell','input',' '.join(op))
 elif arg=='ui':
  focus()
  import xml.etree.ElementTree as ET
  tree=ET.fromstring(adb('shell','uiautomator dump /data/local/tmp/nrk-spatial-q-ui.xml >/dev/null && cat /data/local/tmp/nrk-spatial-q-ui.xml'))
  for n in tree.iter('node'):
   title=n.get('text') or n.get('content-desc')
   if title:print(title[:70],n.get('bounds'))
 else:
  assert arg.isalnum()
  cv2.imwrite(str(D/(arg+'.png')),screen())
