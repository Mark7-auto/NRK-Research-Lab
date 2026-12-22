from fetch import *
import requests
def get(i):
    lo=i*step;hi=min(lo+step,size)
    dst=parts/str(i)
    if dst.exists() and dst.stat().st_size==hi-lo:return
    tmp=parts/(str(i)+'.chunk')
    for trial in range(12):
        start=lo+ (tmp.stat().st_size if tmp.exists() else 0)
        if start==hi:break
        name=['www.eth3d.net','eth3d.ethz.ch'][(i+trial)%2]
        try:
            with requests.get(f'https://{name}/data/office_dslr_undistorted.7z',headers={'Range':f'bytes={start}-{hi-1}'},stream=True,timeout=(15,25)) as r:
                assert r.status_code==206 and r.headers['Content-Range']==f'bytes {start}-{hi-1}/{size}'
                with tmp.open('ab') as f:
                    for data in r.iter_content(32768):f.write(data)
        except Exception as e:
            print(i,str(e)[:90],flush=True)
            time.sleep(1)
    assert tmp.stat().st_size==hi-lo
    tmp.replace(dst)
    print('OK',i,flush=True)
n=(size+step-1)//step
with ThreadPoolExecutor(10) as pool:
    list(pool.map(get,[n-1,*range(n-1)]))
with open('joined.7z','wb') as f:
    for i in range(n):f.write((parts/str(i)).read_bytes())
