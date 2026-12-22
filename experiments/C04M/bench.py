from project import *
import subprocess
ff=M.parents[1]/'tools/ffmpeg-win-x86_64-v7.1.exe'
def enc(n,w,h):
    return subprocess.Popen([str(ff),'-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}','-r','16','-i','-','-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p','-crf','14',str(M/f'videos/{n}.mp4')],stdin=subprocess.PIPE)
def run(k):
    proc=init(k)
    out={}
    series=rows(k)
    groups=[(n,series[i*65:i*65+65]) for i,n in enumerate(['adaptive','6','8','10'])] if k=='4' else [(k,series)]
    for name,group in groups:
        render=len(group)>10
        stats=[]
        if render:
            solo=enc(name,576,768)
            pair=enc(name+'_ab',1160,804)
        for j,row in enumerate(group):
            a,b,w=proc(row)
            changed=abs(a.astype('i2')-b).max(2)>5
            if j==0:first=b
            if j in (0,len(group)//2,len(group)-1):
                assert not w.any() and np.array_equal(a,b)
                assert abs(first.astype('f')-b).mean()<.05
                a=b=first
            count=[int((w>.25).sum()),int(changed.sum())]
            if k=='4':
                # Evaluation windows only. No ROI passed into extraction or rendering.
                count.extend([int(changed[84:139,362:393].sum()),int(changed[229:330,309:390].sum())])
            stats.append(count)
            if name=='adaptive' and 4<=j<=16:np.save(M/f'data/track{j}.npy',b)
            if render and j<len(group)-1:
                solo.stdin.write(b.tobytes())
                pair.stdin.write(strip([a,b],['外缘补偿基线','C04M 自动分层']).tobytes())
            if j in (len(group)//4,3*(len(group)//4)):
                c=b.copy();c[w>.25]=[20,229,140]
                strip([a,b,c],['外缘补偿基线','自动分层','实际补入']).resize((1044,482)).save(M/f'figures/{name}_{j}_test.png')
                if k=='4':
                    tag='adaptive' if name=='adaptive' else name
                    ref=np.load(M.parent/f'C04L/data/{tag}_{j}.npz')['new']
                    strip([v[45:395,270:570] for v in (a,ref,b)],['外缘补偿基线','C04L 手工分区','C04M 自动分区']).save(M/f'figures/{name}_{j}_vs.png')
        if render:
            for p in (solo,pair):
                p.stdin.close();assert p.wait()==0
        out[name]=stats
        print(name,np.max(stats,axis=0),flush=True)
    os.chdir(M)
    Path(f'data/{k}_stats.json').write_text(json.dumps(out))
if __name__=='__main__':
    for k in sys.argv[1:] or ids:run(k)
