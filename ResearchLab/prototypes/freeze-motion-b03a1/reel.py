from renderer import *
import json
from PIL import Image
def run():
    folder=OUT/'v2'
    path=OUT/'before-after.mp4'
    keys=['10_M2_010','10_M4_020','19_M2_010','06_M2_010','02_M2_010','20_M2_010']
    cmd=B.build_ffmpeg_cmd(C.FFMPEG_DEFAULT,path,1080,720)
    cmd[1]='-n'
    cmd[cmd.index('-crf')+1]='10'
    with subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        for k in keys:
            w=488 if k.startswith('10') else 540
            frames=[B.iter_raw_frames(C.FFMPEG_DEFAULT,p/(k+'.mp4'),w,720) for p in (DATA/'videos',folder)]
            for a,b in zip(*frames,strict=True):
                frame=np.zeros((720,1080,3),dtype=np.uint8)
                frame[:,540-w:540]=a
                frame[:,540:540+w]=b
                proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        assert proc.wait()==0
    assert sum(1 for _ in B.iter_raw_frames(C.FFMPEG_DEFAULT,path,1080,720))==540
    for version in ('v1','v2'):
        p=OUT/version
        with open(p/'compare.csv') as f: data=list(csv.DictReader(f))
        assert len(data)==15
        def col(name): return np.array([float(row[name]) for row in data])
        assert (col('new_peak')<col('old_peak')).all()
        assert (col('new_peak_frame')!=44).all()
        print(version,sum(q.stat().st_size for q in p.glob('*.mp4')))
        for a in [col('old_ratio'),col('new_ratio'),1-col('new_center')/col('old_center'),1-col('new_peak')/col('old_peak'),col('max_extended'),col('max_raw_hole'),col('max_residual')]:
            print(np.round([a.min(),np.median(a),a.max()],6))
        for k in keys:
            if (p/(k+'.png')).exists(): Image.open(p/(k+'.png')).verify()
    print('verified')
if __name__=='__main__':run()
