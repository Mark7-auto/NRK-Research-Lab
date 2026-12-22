from score import *
from PIL import ImageFont,ImageDraw
def sync(tag):
    a=frame(tag).astype('i2')
    b=frame(tag,'blk').astype('i2')
    m=frame(tag,'mag').astype('i2')
    mask=(m[:,:,0]-b[:,:,0])<=1
    return float(abs(a[mask]-b[mask]).mean())
def main():
    hashes=json.loads((ROOT/'data/changes.json').read_text())
    captures=[json.loads((ROOT/'data'/(mode+'.json')).read_text())['captures'] for mode in ('raw','auto','safe')]
    assert all(len(c)==74 for c in captures)
    for a,b,c in zip(*captures):
        assert a['pose']==b['pose']==c['pose'] and a['group']==b['group']==c['group']
        assert a['pose']['angles']==dict(x=0,y=-180,z=0)
    report={}
    for k in samples:
        src,path=files(k)
        assert sha(src)==hashes[k]['photo'] and sha(path)==hashes[k]['model']
        out=ROOT/'data'/(k+'safe.ply')
        idx=np.load(ROOT/'data'/(k+'safe.npy'))
        a,_=parse_ply_vertices_and_meta(path)
        b,_=parse_ply_vertices_and_meta(out)
        for col in a.dtype.names:
            if col!='opacity':assert np.array_equal(a[col],b[col])
        assert np.array_equal(np.flatnonzero(a['opacity']!=b['opacity']),idx)
        if not len(idx): assert sha(path)==sha(out)
        # Compare settled return poses. Keep the first capture for warm-up diagnostics only.
        n=33 if k in ['10','15'] else 4
        raw=frame(k+'raw_'+str(n-1))
        new=frame(k+'safe_'+str(n-1))
        ref=np.asarray(Image.open(ROOT/'figures'/(k+'_ref.png')))
        changed=np.abs(raw.astype(float)-new).max(2)>5
        dark=ref.max(2)<70
        e,f=[np.abs(a.astype(float)-ref).mean(2) for a in [raw,new]]
        def metric(mask):
            return dict(count=int(mask.sum()),before=float(e[mask].mean()),after=float(f[mask].mean()),worse5=int(((f-e>5)&mask).sum())) if mask.any() else dict(count=0)
        d=report[k]=dict(n=len(idx),changed=metric(changed),dark=metric(changed&dark),all=metric(np.ones_like(changed)))
        n=33 if k in ['10','15'] else 4
        d['startup']={}
        for mode in ['raw','safe']:
            first=frame(k+mode+'_0')
            last=frame(k+mode+'_'+str(n-1))
            d['startup'][mode]=float(abs(first.astype(float)-last).mean())
            if n==33: assert np.array_equal(frame(k+mode+'_16'),last)
            assert sync(k+mode+'_'+str(n-1))<.01
        if not len(idx):
            for i in range(1,n):assert np.array_equal(frame(k+'raw_'+str(i)),frame(k+'safe_'+str(i)))
            continue
        x,y,w,h=({'10':(478,392,268,380),'15':(220,610,268,380)})[k]
        mask=np.zeros_like(changed);mask[y:y+h,x:x+w]=True
        d['crop']=metric(mask)
        d['outside']=metric(changed&~mask)
        d['upper']=metric(changed&(np.indices(changed.shape)[0]<350))
        strip([a[y:y+h,x:x+w] for a in [ref,raw,new]],['原始照片','原模型','自动修正后']).save(ROOT/'figures'/(k+'_final.png'))
        enc=subprocess.Popen([str(ROOT.parents[1]/'tools/ffmpeg-win-x86_64-v7.1.exe'),'-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24','-s','1544x1060','-r','12','-i','-','-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p','-crf','16','-movflags','+faststart',str(ROOT/'videos'/(k+'.mp4'))],stdin=subprocess.PIPE)
        for i in range(1,n):
            a,b=[frame(k+mode+'_'+str(i)) for mode in ['raw','safe']]
            enc.stdin.write(strip([a,b],['原模型','自动修正后']).tobytes())
        enc.stdin.close()
        assert enc.wait()==0
    (ROOT/'data/final.json').write_text(json.dumps(report,indent=2))
    print(report)
if __name__=='__main__':main()
