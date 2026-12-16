from renderer import *
from PIL import Image
def inspect(path,w,h):
    meta=B.probe_video(C.FFMPEG_DEFAULT,path)
    assert meta['fps']==30 and meta['duration_s']==3 and meta['audio_tracks']==0 and meta['codec']=='h264'
    a=np.stack(list(B.iter_raw_frames(C.FFMPEG_DEFAULT,path,w,h)))
    assert len(a)==90 and a[:,::8,::8].mean((1,2,3)).min()>5
    x=T.as_tensor(a,device=DEV,dtype=T.float32)
    d=T.diff(x,dim=0).abs().mean((1,2,3)).cpu().numpy()
    velocity=np.diff([-np.cos(i*np.pi/89) for i in range(90)])
    norm=d/velocity
    sharp=(x[::10,:,1:]-x[::10,:,:-1]).abs().mean().item()
    return a, [d[44],d[44]/np.median(d[39:50]),norm[44]/np.median(np.delete(norm[39:50],5)),d.max(),d.argmax(),d.sum(),sharp],d
def main(folder):
    with open(folder/'coverage.csv') as f: coverage=list(csv.DictReader(f))
    cols='center ratio speed_ratio peak peak_frame total gradient'.split()
    with open(folder/'compare.csv','w',newline='') as f,open(folder/'diff.csv','w',newline='') as df:
        log=csv.writer(f)
        dl=csv.writer(df)
        dl.writerow(['id','from','old','new'])
        log.writerow(['id']+[tag+c for tag in ('old_','new_') for c in cols]+['max_raw_hole','max_extended','max_residual','max_endpoint_mae'])
        for row in rows():
            k=row['video_id']
            old=DATA/'videos'/(k+'.mp4')
            new=folder/old.name
            assert B.sha256_file(old)==row['video_sha256']
            w,h=int(row['video_width']),int(row['video_height'])
            a,x,da=inspect(old,w,h)
            b,y,db=inspect(new,w,h)
            endpoint=max(np.abs(q[0].astype('i2')-q[-1]).mean() for q in (a,b))
            stats=[max(float(r[c]) for r in coverage if r['id']==k) for c in ['raw_hole','extended_region','residual']]
            log.writerow([k,*x,*y,*stats,endpoint])
            dl.writerows([k,i,l,r] for i,(l,r) in enumerate(zip(da,db)))
            print(k,np.round([x[1],y[1],x[0],y[0],x[3],y[3],y[4],y[6]/x[6]],3),flush=True)
            if k[:5] in ('10_M4','02_M2','06_M3','19_M2','20_M2','10_M2'):
                xx,yy={'10':(224,65),'19':(168,105),'06':(55,60),'02':(100,100),'20':(175,210)}[k[:2]]
                Image.fromarray(np.vstack([np.hstack([q[i,yy:yy+260,xx:xx+264] for i in (0,44,45,89)]) for q in (a,b)])).save(folder/(k+'.png'))
            del a,b
if __name__=='__main__': main(OUT/sys.argv[1])
