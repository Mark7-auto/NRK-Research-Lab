import numpy as np
from pathlib import Path
for p in [Path('G:/NRK-Backups/HEIC-OPPO-20261217/portrait.ply'),*Path('models').glob('*.ply')]:
 with open(p,'rb') as f:
  while (s:=f.readline()).strip()!=b'end_header':
   if s.startswith(b'element vertex'):n=int(s.split()[-1])
  xyz=np.fromfile(f,'<f4',14*n).reshape(-1,14)[:n//2,:3]
  fx=np.fromfile(f,'<f4',25)[16];w,h=np.fromfile(f,'<u4',2)
  print(p,fx,w,h,2*np.rad2deg(np.arctan(h/2/fx)))
  print(np.median(xyz[:,2].reshape(6,128,6,128),axis=(1,3)).round(2))
