from run import *
sheet=Image.new('RGB',(1110,4*336))
for i,(n,x,y) in enumerate([('10_4',505,50),('10_4',440,258),('15_2',167,202),('19_4',460,20),('10_20',380,20)]):
    raw=read(n)
    hi=read('hi_'+n)
    pre=rgb(np.array(Image.open(H/'data'/(n+'_noaa.png'))))
    aa=rgb(np.array(Image.open(H/'data'/(n+'.png'))))
    def reduce(c):
        return F.avg_pool2d(c.permute(2,0,1)[None],2,2)[0].permute(1,2,0)
    def alpha(a):return trans(rgb(a[1]),rgb(a[2]))
    t=torch.maximum(alpha(raw),reduce(alpha(hi)[...,None])[...,0])
    solid=1-smooth(expand(t,2)/.06)
    same=(abs(pre-rgb(raw[0])).amax(2)<.01).float()
    high=reduce(rgb(hi[0]))
    hiAA=antialias(high)
    edge=(expand(pre.mean(2),2)+expand(-pre.mean(2),2))
    match=1-smooth((box(abs(pre-high).mean(2),2)-.045)/.08)
    factor=match*solid*same*smooth((edge-.07)/.18)
    cap=.015+.095*smooth((pre.amax(2)-.27)/.25)
    result=aa+factor[...,None]*torch.clamp(hiAA-aa,-cap[...,None],cap[...,None])
    result=torch.maximum(pre-cap[...,None],torch.minimum(pre+cap[...,None],result))
    Image.fromarray(byte(result)).save(H/'figures'/(n+'_hq.png'))
    print(n,int((factor>.5).sum()),float(abs(result-pre)[pre.amax(2)<70/255].max()*255))
    if i<4:
        arr=[np.asarray(Image.fromarray(byte(c)[y:y+100,x:x+122]).resize((366,300),Image.Resampling.NEAREST)) for c in [pre,aa,result]]
        sheet.paste(strip(arr,['关闭平滑  3×','沿轮廓平滑  3×','双倍采样 + 平滑  3×']),(0,i*336))
sheet.save(H/'figures/edges_hq.png')


