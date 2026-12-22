from repair import *
report={}
for key in '10 15 19 20 L1 L2 L3 02 10_x 15_x 19_x 20_x'.split():
    rows=json.loads((H/'data'/(key+'.json')).read_text())
    assert rows[-1]['return']==0 and max(r['darkMax'] for r in rows)<=4
    report[key]=[r['rim'] for r in rows[1:-1]]
pairs=np.array([v[1:] for k in report if k.endswith('_x') for v in report[k]])
print(pairs,1-pairs[:,1].mean()/pairs[:,0].mean())
ff=str(H.parents[1]/'tools/ffmpeg-win-x86_64-v7.1.exe')
for k in ('10','19'):
    raw=subprocess.check_output([ff,'-v','error','-i',str(H/'videos'/(k+'.mp4')),'-f','rawvideo','-pix_fmt','rgb24','-'])
    frames=np.frombuffer(raw,np.uint8).reshape(32,612,1736,3)[:,36:]
    series=[]
    for x in (0,868):
        a=frames[:,:,x:x+864]
        edge=np.concatenate((a[:,:,:100],a[:,:,-100:]),2)
        dif=np.abs(edge.astype(np.int16)-np.roll(edge,1,0)).mean((1,2,3))
        series.append([float(dif.mean()),float(dif.max()),int(dif.argmax())])
    print(k,series)
    report[k+'_frame_differences']=series
sheet=Image.new('RGB',(888,3*336))
for i,(n,x,y) in enumerate([('10_4',505,50),('10_4',440,258),('15_2',167,202)]):
    arr=[]
    for suffix in ('_noaa',''):
        im=Image.open(H/'data'/(n+suffix+'.png'))
        arr.append(np.array(im.crop((x,y,x+146,y+100)).resize((438,300),Image.Resampling.NEAREST)))
    sheet.paste(strip(arr,['关闭轮廓平滑  3×','开启轮廓平滑  3×']),(0,i*336))
sheet.save(H/'figures/edges.png')
# Identical fixed framing, full vs 1.12x; no per-frame camera changes.
for k in ['10_4','L2_1','19_4']:
    a=Image.open(H/'data'/(k+'.png'))
    b=a.crop((46,31,818,545)).resize(a.size,Image.Resampling.LANCZOS)
    strip([np.array(a),np.array(b)],['全画幅 H','固定约 1.12×']).save(H/'figures'/(k+'_crop.png'))
(H/'data/verified.json').write_text(json.dumps(report,indent=2))

