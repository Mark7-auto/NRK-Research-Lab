from demo import *
ff=str(I.parents[1]/'tools/ffmpeg-win-x86_64-v7.1.exe')
def enc(name,w,h):
    return subprocess.Popen([ff,'-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}','-r','16','-i','-','-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p','-crf','14','-movflags','+faststart',f'videos/{name}.mp4'],stdin=subprocess.PIPE)
if __name__=='__main__':
    proc=new()
    counts={}
    for angle in ([5] if "--only5" in sys.argv else [6,8,10,5]):
        if angle==5:caps=json.loads(Path("data/adaptive.json").read_text())["captures"]
        solo=enc(f'orbit{angle}',576,768)
        pair=enc(f'door{angle}',992,792)
        counts[angle]=[]
        for j,row in enumerate(r for r in caps if r['kind']==angle):
            a,b,m,n,l=proc(row)
            if j in (0,32,64):
                assert np.array_equal(a,b)
                if j==0:first=b
                else:
                    delta=abs(first.astype(float)-b)
                    print(angle,j,delta.mean(),delta.max())
                    assert delta.mean()<.05
                    b=first
                    a=first
            c=b.copy()
            c[l]=[245,185,65]; c[m]=[20,210,165]
            counts[angle].append([int(m.sum()),n,int(l.sum())])
            close=strip([v[50:410,285:533] for v in [a,b]],['仅边缘补偿','加入人物后方背景'])
            if j in (16,48):
                Image.fromarray(b).save(f'figures/{angle}_{j}.png')
                strip([v[50:410,305:545] for v in [a,b,c]],['原方案','新方案','绿为实帧，黄为延展']).save(f'figures/{angle}_{j}_detail.png')
            if j<64:
                solo.stdin.write(b.tobytes())
                pair.stdin.write(close.resize((992,792),Image.Resampling.LANCZOS).tobytes())
        for out in (solo,pair):
            out.stdin.close()
            assert out.wait()==0
        print(angle,counts[angle][16],flush=True)
    Path('data/counts5.json' if '--only5' in sys.argv else 'data/counts.json').write_text(json.dumps(counts))



