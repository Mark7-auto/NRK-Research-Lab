from concurrent.futures import ThreadPoolExecutor
import subprocess,time,os
from pathlib import Path
size=288765137
step=2097152
parts=Path('parts')
parts.mkdir(exist_ok=True)
def part(i):
    lo=i*step; hi=min(size,lo+step)-1
    dst=parts/str(i)
    if dst.exists() and dst.stat().st_size==hi-lo+1:return True
    for j in range(4):
        name=['www.eth3d.net','eth3d.ethz.ch'][(i+j)%2]
        start=time.time()
        res=subprocess.run(['curl.exe','-fsSL','--connect-timeout','12','--max-time','90','--speed-limit','12000','--speed-time','20','-D',str(dst)+'.txt','-r',f'{lo}-{hi}',f'https://{name}/data/office_dslr_undistorted.7z','-o',str(dst)+'.part'])
        if res.returncode==0 and f'content-range: bytes {lo}-{hi}/{size}' in Path(str(dst)+'.txt').read_text().lower() and os.stat(str(dst)+'.part').st_size==hi-lo+1:
            os.replace(str(dst)+'.part',dst)
            print(i,name,round(time.time()-start,1),flush=True)
            return True
    return False
if __name__=='__main__':
    n=(size+step-1)//step
    with ThreadPoolExecutor(6) as pool:
        status=list(pool.map(part,[n-1,*range(n-1)]))
    assert all(status)
    with open('joined.7z','wb') as f:
        for i in range(n):f.write((parts/str(i)).read_bytes())

