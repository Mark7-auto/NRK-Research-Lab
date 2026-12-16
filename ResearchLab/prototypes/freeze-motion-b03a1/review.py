from renderer import *
import html
def motion(a):
    # Project each frame difference on the signed central image gradient.
    # Use the local 5-step signed change to select coherent regions.
    x=T.as_tensor(a[41:49],device=DEV,dtype=T.float32).mean(3)
    g=(x[3]+x[4])*.5
    gx=(g[:,2:]-g[:,:-2])*.5
    change=x[-1,:,1:-1]-x[0,:,1:-1]
    keep=(gx.abs()>12)&(change.abs()>4)
    sign=(gx*change).sign()
    vals=(x[:,:,1:-1].diff(dim=0)*gx*sign*keep).sum((1,2))/(gx.square()*keep).sum().clamp_min(1)
    return vals.cpu().numpy()
def main(folder):
    cards=[]
    with open(folder/'motion.csv','w',newline='') as f:
        log=csv.writer(f)
        log.writerow(['id','version','endpoint_mae',*range(41,48)])
        for row in rows():
            k=row['video_id']
            w,h=int(row['video_width']),int(row['video_height'])
            values=[]
            for src in (DATA/'videos',folder):
                a=np.stack(list(B.iter_raw_frames(C.FFMPEG_DEFAULT,src/(k+'.mp4'),w,h)))
                e=np.abs(a[0].astype('i2')-a[-1]).mean()
                m=motion(a)
                log.writerow([k,src.name,e,*m])
                values.extend([round(e,2),round(float(m[3]/np.median(np.delete(m,3))),2)])
                del a
            print(k,values,flush=True)
            cards.append(f'<button onclick="loadClip(this)" data-id="{k}">{k[:2]} · {row["target_parallax_pct"]}%</button>')
    page="""<!doctype html><meta charset="utf-8"><title>NRK · B-03A.1</title>
<style>body{background:#151618;color:#eee;font:16px system-ui;text-align:center;margin:1em auto;max-width:1150px}button{background:#303238;color:#eee;border:0;padding:8px;margin:3px;cursor:pointer;border-radius:6px}button.sel{background:#b8d8fd;color:#13263c}video{max-width:100%;height:57vh}section{display:flex;justify-content:center;gap:8px}section div{max-width:49%}input{width:55%}p{margin:6px}</style>
<h3>NRK &nbsp; / &nbsp; B-03A.1 &nbsp; · &nbsp; 本机对照</h3><nav>CARDS</nav>
<section><div><p>原版 P1</p><video muted playsinline id="a"></video></div><div><p>新版 · 连续加权与局部延展</p><video muted playsinline id="b"></video></div></section>
<p><button onclick="toggle()">播放 / 暂停</button><button onclick="seek(0)">首帧</button><button onclick="seek(+bar.value-1)">−1</button><button onclick="seek(44)">44</button><button onclick="seek(45)">45</button><button onclick="seek(+bar.value+1)">+1</button><button onclick="seek(89)">末帧</button><button onclick="rate=rate===1?.25:1;a.playbackRate=b.playbackRate=rate;this.textContent=rate+'×'">1×</button></p>
<input type="range" min="0" max="89" value="0" id="bar" oninput="seek(this.value)"> <span id="num">0</span>
<script>
let rate=1;
function loadClip(el){document.querySelectorAll('nav button').forEach(x=>x.classList.toggle('sel',x===el));let file=el.dataset.id+'.mp4';a.src='file:///G:/NRK-Spatial/ResearchLab/outputs/b03a-freeze-motion/videos/'+file;b.src=file;bar.value=num.textContent=0;a.playbackRate=b.playbackRate=rate}
function seek(i){a.pause();b.pause();bar.value=i;num.textContent=bar.value;a.currentTime=b.currentTime=(+bar.value+.2)/30}
function toggle(){if(a.paused){if(a.ended||b.ended)seek(0);a.play();b.play()}else seek(Math.floor(a.currentTime*30))}
function tick(){if(!a.paused){bar.value=Math.floor(a.currentTime*30);num.textContent=bar.value;if(Math.abs(a.currentTime-b.currentTime)>.065)b.currentTime=a.currentTime}requestAnimationFrame(tick)}
loadClip(document.querySelectorAll('nav button')[3]);tick()
</script>"""
    (folder/'index.html').write_text(page.replace('CARDS',''.join(cards)),encoding='utf8')
if __name__=='__main__':main(OUT/sys.argv[1])
