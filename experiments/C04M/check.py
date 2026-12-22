from bench import *
from PIL import Image
def compare():
    sources=[cv2.VideoCapture(str(d/'videos/adaptive.mp4')) for d in [M.parent/'C04L',M]]
    p=enc('manual_auto',1216,772)
    for i in range(64):
        frames=[cap.read()[1][45:395,270:570,::-1] for cap in sources]
        p.stdin.write(strip(frames,['C04L 手工分区','C04M 自动分区']).resize((1216,772),Image.Resampling.LANCZOS).tobytes())
    p.stdin.close()
    assert p.wait()==0
    for cap in sources:cap.release()
def check():
    files=list((M/'videos').glob('*.mp4'))
    assert len(files)==11
    counts={}
    for v in files+[I/'videos/14_compare.mp4',I/'videos/14_orbit.mp4']:
        raw=subprocess.check_output([str(ff),'-v','error','-xerror','-i',str(v),'-vf','scale=72:96','-pix_fmt','rgb24','-f','rawvideo','-'])
        count=len(raw)//(72*96*3)
        assert count==(48 if v.name.startswith('14') else 64)
        counts[v.name]=count
    for name in ['14_12','14_36','14_real','14_full']:
        Image.open(I/f'figures/{name}.png').verify()
    grid=Image.new('RGB',(920,640))
    for j,k in enumerate(ids):
        tile=Image.open(M/f'figures/{k}_layers.png').crop((0,0,580,402)).resize((460,320))
        grid.paste(tile,(460*(j%2),320*(j//2)))
    grid.save(M/'figures/layers.png')
    print(counts)
    (M/'data/decode.json').write_text(json.dumps(counts))
if __name__=='__main__':compare();check()

