from pathlib import Path
import numpy as np,json
s={}
for k,(u,v) in {14:(320,352),4:(350,280),10:(300,320),17:(300,324)}.items():
    p=Path(f'models/I{k}.ply')
    if not p.exists():continue
    b=p.read_bytes()
    a=np.frombuffer(b,dtype='<f4',count=1179648*14,offset=b.index(b'end_header\n')+11).reshape(-1,14)
    x,y,z=a[:,:3].T
    sel=(abs(x*665.64/z+288-u)<32)&(abs(y*665.64/z+384-v)<32)&(z>0)
    print(k,np.percentile(z[sel],[15,35,50,80]),np.percentile(z,[10,50,90]))
    s[str(k)]=float(np.percentile(z[sel],35))
Path('data/depth.json').write_text(json.dumps(s))
p=Path('scripts/c04c_server.mjs')
a=p.read_text()
a=a[:a.index('for(const id')]+"for(const id of ['4','14','10','17']) PLYS['I'+id]=path.join(expDir,'models','I'+id+'.ply');\n"+a[a.index('const scalarSizes'):]
p.write_text(a)


