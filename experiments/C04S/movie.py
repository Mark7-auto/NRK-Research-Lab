from show import panel,subprocess
from layers import *
ff='../../tools/ffmpeg-win-x86_64-v7.1.exe'
def poses(s):
 return [v['pose'] for v in json.loads(Path('data/fly_'+s+'.json').read_text())['captures']]
assert poses('S')==poses('U') and len(poses('U'))==150
def writer(name,w,h):
 return subprocess.Popen([ff,'-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}','-r','30','-i','-','-an','-c:v','libx264','-crf','14','-preset','veryfast','-pix_fmt','yuv420p','-movflags','+faststart','videos/'+name+'.mp4'],stdin=subprocess.PIPE)
single=writer('river86',576,768)
both=writer('compare',1156,806)
summary=[]
for i in range(150):
 ims=[read(f'river{s}fly_{i}',Path('.')) for s in ['S','U']]
 a,b=[x[0] for x in ims]
 step=43*(1-np.cos(np.pi*i/149))
 summary.append([float(step)]+[int((m>.25).sum()) for im,m in ims])
 single.stdin.write(b.tobytes())
 both.stdin.write(panel([a,b],[f'C04R    /    {step:.1f}%',f'C04S    /    {step:.1f}%']).tobytes())
for p in (single,both):
 p.stdin.close();assert p.wait()==0
for p in Path('videos').glob('*.mp4'):
 frames=subprocess.check_output([ff,'-v','error','-xerror','-i',p,'-vf','scale=48:64','-pix_fmt','rgb24','-f','rawvideo','-'])
 assert len(frames)==150*48*64*3
 print(p,'verified')
Path('data/flight.json').write_text(json.dumps(summary))
print(np.max(summary,0))
cv2.imwrite('figures/route.png',panel([cv2.resize(view('river',i,'U')[0],(288,384),interpolation=cv2.INTER_AREA) for i in (0,29,37,43)],['起点','上轮终点 58%','74%','本轮终点 86%']))
cv2.imwrite('figures/detail.png',np.vstack([panel([view('river',i,s)[0][190:470,:215] for s in ('','S','U')],[f'原始  {i*2}%','C04R','C04S']) for i in (37,43)]))
