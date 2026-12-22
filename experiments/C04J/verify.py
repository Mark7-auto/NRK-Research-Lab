from videos import *
def decode(path):
    b=subprocess.check_output([ff,'-v','error','-xerror','-i',str(path),'-pix_fmt','rgb24','-f','rawvideo','-'])
    w,h=(992,792) if 'door' in str(path) else (576,768)
    return np.frombuffer(b,dtype=np.uint8).reshape(-1,h,w,3)
if __name__=='__main__':
    data=np.load('data/door.npz')
    seq=np.load(I/'data/4.npy',mmap_mode='r')
    y,x=np.mgrid[:768,:576]
    z=np.load('data/z.npy')
    test=(x>=414)&(x<=455)&(y>=198)&(y<312)&(z>4.5)&(z<7)&data['valid']&~data['fit']
    e=abs(data['rgb']*255-seq[45]).mean(2)[test]
    print('visible',len(e),e.mean(),np.median(e),np.percentile(e,90))
    check=dict(n=len(e),mae=float(e.mean()),p90=float(np.percentile(e,90)),videos={})
    clips=[]
    for k in [4,6,8,10,5]:
        seq=decode(I/'videos/4_orbit.mp4' if k==4 else f'videos/orbit{k}.mp4')
        if k==4:assert len(seq)==48
        else:assert len(seq)==len(decode(f'videos/door{k}.mp4'))==64
        clips.append(seq)
        check['videos'][k]=len(seq)
    enc1=enc('ranges',1160,1608)
    enc2=enc('adaptive_vs_4',1160,804)
    for i in range(64):
        v=[s[round(i*len(s)/64)%len(s)] for s in clips]
        first=strip(v[:2],['上一轮 ±4°','±6°'])
        second=strip(v[2:4],['±8°','±10°'])
        sheet=np.concatenate([np.asarray(first),np.asarray(second)])
        enc1.stdin.write(sheet.tobytes())
        enc2.stdin.write(strip([v[0],v[4]],['上一轮 ±4°','门侧 6°  /  书架侧 4°']).tobytes())
        if i in (16,48):
            strip(v[:4],['上一轮 ±4°','±6°','±8°','±10°']).resize((1160,402),Image.Resampling.LANCZOS).save(f'figures/range{i}.png')
    for proc in (enc1,enc2):
        proc.stdin.close()
        assert proc.wait()==0
    for name in ['ranges','adaptive_vs_4']:
        out=subprocess.check_output([ff,'-v','error','-xerror','-i',f'videos/{name}.mp4','-vf','scale=72:96','-pix_fmt','rgb24','-f','rawvideo','-'])
        assert len(out)==64*72*96*3
        check['videos'][name]=64
    Path('data/verified.json').write_text(json.dumps(check,indent=2))

