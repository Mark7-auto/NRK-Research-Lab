import sys,hashlib
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'ResearchLab/prototypes/freeze-motion-b03a1'))
from renderer import B,C,Renderer,sample,rows,DEV
import tests
tests.synthetic()
assert C.FFMPEG_DEFAULT.is_file() and C.LIBRARY_DIR.is_relative_to(root)
assert C.OUTPUT_ROOT.is_relative_to(root)
for row in rows():
    assert B.sha256_file(C.OUTPUT_ROOT/'videos'/(row['video_id']+'.mp4'))==row['video_sha256']
assert len(rows())==15
for k in ('02','06','09','10','19','20'):
    s=sample(k)
    rgb,stat=Renderer(s).frame(0.)
    c=s['crop']
    assert (rgb==B.to_u8(s['rgb_pre'][c['y0']:c['y1'],c['x0']:c['x1']])).all() and not stat.any()
    print('center OK',k,DEV)
apk=next((root/'ML-SHARP/delivery/2026-12-17-OPPO-preview-1.2.2').glob('*.apk'))
assert B.sha256_file(apk)=='40a696ae736120a0e00608f7585b0ed7aa8c1800845be27a2baaa3673d6a06c0'
print('APK, 15 reference videos and FFmpeg path OK')
