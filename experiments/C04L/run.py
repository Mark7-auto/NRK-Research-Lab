from layer import *
import subprocess
def encode(name,w,h):
    return subprocess.Popen([ff,'-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}','-r','16','-i','-','-c:v','libx264','-pix_fmt','yuv420p','-preset','veryfast','-crf','14','-movflags','+faststart',str(L/'videos'/(name+'.mp4'))],stdin=subprocess.PIPE)
def run():
    proc=camera()
    report={}
    for kind in [5,6,8,10]:
        name='adaptive' if kind==5 else str(kind)
        solo=encode(name,576,768)
        comp=encode(name+'_compare',1168,792)
        stats=[];check=[]
        series=[r for r in rows if r['kind']==kind]
        assert len(series)==65
        for n,r in enumerate(series):
            raw,j,out,counts,wt=proc(r)
            if n in (0,32,64):
                assert np.array_equal(raw,out) and not wt.any()
                if n==0:first=out
                check.append(float(abs(out.astype('f')-first).mean()))
                assert check[-1]<.05
                out=j=first
            stats.append(counts)
            detail=strip([v[40:400,278:566] for v in [j,out]],['C04J','C04L'])
            if n in (16,48):
                detail.save(L/'figures'/f'{name}_{n}.png')
                np.savez_compressed(L/'data'/f'{name}_{n}.npz',old=j,new=out,weight=wt)
            if n<64:
                solo.stdin.write(out.tobytes())
                comp.stdin.write(detail.resize((1168,792),Image.Resampling.LANCZOS).tobytes())
        for p in (solo,comp):
            p.stdin.close()
            assert p.wait()==0
        report[name]=dict(counts=stats,center=check)
        print(name,check,stats[16],flush=True)
    (L/'data/stats.json').write_text(json.dumps(report))
if __name__=='__main__':run()
