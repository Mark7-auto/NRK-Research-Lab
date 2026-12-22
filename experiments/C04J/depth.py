import sys
sys.path.insert(0,'../C04H')
from repair import *
from plane import camera_basis_t
from pathlib import Path
src=Path('../C04I')
SAMPLES['4']={'ply':src/'models/I4.ply'}
pose=json.loads((src/'data/poses.json').read_text())['captures'][0]['pose']
if __name__=='__main__':
    proxy=PlyDepthAnisoProxy('4')
    z=proxy.render_maps(pose,576,768,False)['z_near']
    np.save('data/z.npy',z)
    print('x',list(range(330,490,10)))
    for y in range(60,400,20):
        print(y,*[round(float(np.median(z[y-3:y+4,x-3:x+4])),1) for x in range(330,490,10)])

