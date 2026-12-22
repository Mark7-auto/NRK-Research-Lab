from render import *
from score import strip
from PIL import Image
import subprocess
def main():
    c=Cameras('official')
    scene=Scene(c)
    # Training-only center, desk view for visual review, sideways travel +/- 5 cm.
    i=21
    ids=[i]+c.neighbors[i][:4]
    ff='../../tools/ffmpeg-win-x86_64-v7.1.exe'
    enc=subprocess.Popen([ff,'-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s','1212x304','-r','12','-i','-','-c:v','libx264','-crf','14','-pix_fmt','yuv420p','results/motion.mp4'],stdin=subprocess.PIPE)
    def cloud(group):
        p,v,kind,index,actual=[torch.cat(t) for t in zip(*(scene.cloud[j] for j in group))]
        q=torch.ones(26,device=device)
        q[group]=T([1/(1+.3*j) for j in range(len(group))])
        return [p,actual,kind,index,q[index.long()]]
    def draw(data,shift):
        return raster(*data,c.K[i],c.R[i],c.C[i]+c.R[i,0]*shift,c.h,c.w)
    allpts=cloud(ids)
    measured=[v[allpts[2]==0] for v in allpts]
    single=[v[measured[3]==i] for v in measured]
    cache=[];stats=[]
    for j in range(-12,13):
        shift=j*.05/12
        one,d1,_=draw(single,shift)
        both,d2,_=draw(measured,shift)
        full,d3,_=draw(allpts,shift)
        alpha=np.isfinite(d3)&~np.isfinite(d2)
        actual=np.isfinite(d2)&~np.isfinite(d1)
        vis=both.copy();vis[alpha]=full[alpha];vis[~np.isfinite(d3)]=[120,45,88]
        one[~np.isfinite(d1)]=[120,45,88]
        trace=(vis*.35).astype(np.uint8);trace[actual]=[150,225,50];trace[alpha]=[0,170,255]
        frame=strip([('单视角',one),('多视角与小孔补深度',vis),('绿色 新实拍覆盖    黄色 补深度',trace)])
        cache.append(frame)
        if not j:center=both
        stats.append([j,int(actual.sum()),int(alpha.sum()),int((~np.isfinite(d3)).sum())])
    again=draw(measured,0)[0]
    print(i,ids,stats[0],stats[12],stats[24],'return',float(abs(again.astype(float)-center).mean()))
    for frame in cache+cache[-2:0:-1]:enc.stdin.write(frame.tobytes())
    enc.stdin.close()
    assert enc.wait()==0
    subprocess.run([ff,'-v','error','-xerror','-i','results/motion.mp4','-f','null','-'],check=True)
    Path('results/motion.json').write_text(json.dumps(stats))
if __name__=='__main__':main()

