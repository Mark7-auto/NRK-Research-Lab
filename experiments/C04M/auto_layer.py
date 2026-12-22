from prepare import *
from scipy.spatial import cKDTree
def compatible(ref,bg,candidate,query):
    # Joint position and Lab nearest neighbor. A match always comes from a measured surface.
    def vectors(im,m):
        lab=cv2.cvtColor(cv2.GaussianBlur(im,(3,3),.85),cv2.COLOR_RGB2LAB)
        u,v=np.where(m)
        return np.column_stack([u/50,v/60,lab[m]/[18,8,8]])
    if not query.any() or not bg.any():return np.zeros_like(query)
    near=cKDTree(vectors(ref,bg))
    distance,_=near.query(vectors(candidate,query),distance_upper_bound=1.05)
    passed=np.zeros_like(query)
    passed[query]=np.isfinite(distance)
    return passed

def dil(m,r):
    return cv2.dilate(m.astype('uint8'),np.ones((2*r+1,2*r+1),np.uint8))>0
def erode(m,r):return ~dil(~m,r)
def components(m,n):
    _,lab,s,_=cv2.connectedComponentsWithStats(m.astype('uint8'))
    return m&(s[:,4][lab]>=n)
def layers(z):
    modes=peaks(z).tolist()
    if len(modes)<2:modes=np.percentile(z,[20,80]).tolist()
    labels=np.argmin(abs(np.log(z[:,:,None]/np.array(modes))),axis=2)
    return modes,labels
def get_tracks(a,frames):
    gray=cv2.cvtColor(a,cv2.COLOR_RGB2GRAY)
    features=cv2.goodFeaturesToTrack(gray,3000,.002,5,blockSize=5)
    opt=dict(winSize=(21,21),maxLevel=4)
    p=features[:,0]
    tracks=[]
    for b in frames:
        g=cv2.cvtColor(b,cv2.COLOR_RGB2GRAY)
        f,ok,err=cv2.calcOpticalFlowPyrLK(gray,g,features,None,**opt)
        r,back,_=cv2.calcOpticalFlowPyrLK(g,gray,f,None,**opt)
        good=(ok*back)[:,0].astype(bool)&(err[:,0]<22)&(np.linalg.norm(r[:,0]-p,axis=1)<1.25)
        tracks.append((p[good],f[good,0]))
    return tracks
def fit(a,b,pair,support):
    p,q=pair
    x,y=p.round().astype(int).T
    keep=support[y,x]
    if keep.sum()<12:return None
    p,q=p[keep],q[keep]
    mat,inlier=cv2.estimateAffinePartial2D(p,q,method=cv2.RANSAC,ransacReprojThreshold=3.,maxIters=2000)
    if mat is None or inlier.sum()<10 or inlier.mean()<.25:return None
    pts=p[inlier[:,0]>0]
    if np.ptp(pts,axis=0).min()<42:return None
    warped=cv2.warpAffine(b,mat,(576,768),flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP)
    good=support&(warped.max(2)>12)
    bias=np.clip(np.median((a.astype('i2')-warped)[good],axis=0),-15,15)
    warped=(warped+bias).clip(0,255).astype('uint8')
    error=abs(warped.astype('i2')-a).mean(2)
    if np.median(error[good])>15:return None
    # Local support from nearby matches; avoid extrapolating across unrelated planes.
    anchors=np.zeros_like(support,'uint8')
    x,y=pts.round().astype(int).T
    anchors[y,x]=1
    near=cv2.distanceTransform(1-anchors,cv2.DIST_L2,5)<130
    # Permit weakly textured extensions only when the warp also aligns
    # nearby, spatially distinct high contrast features on this depth layer.
    light=cv2.cvtColor(a,cv2.COLOR_RGB2GRAY)
    contrast=cv2.dilate(light,np.ones((5,5),'uint8'))-cv2.erode(light,np.ones((5,5),'uint8'))
    align=good&(contrast>24)&(error<12)
    cells=cv2.boxFilter(align.astype('f'),-1,(101,101),normalize=False)>32
    near|=dil(cells,36)
    return warped,near,dict(matrix=mat.tolist(),bias=bias.tolist(),mae=float(error[good].mean()),inliers=len(pts))
def grow(color,mask,seed):
    lab=cv2.cvtColor(cv2.GaussianBlur(color,(3,3),0),cv2.COLOR_RGB2LAB).astype('i2')
    # A connected path must not cross a strong lightness or chroma boundary.
    edge=np.zeros(mask.shape,bool)
    for axis in [0,1]:
        d=abs(lab-np.roll(lab,1,axis))
        edge|=(d[:,:,0]>20)|(d[:,:,1:].max(2)>9)
    inside=mask&~edge
    _,g=cv2.connectedComponents(inside.astype('uint8'),connectivity=4)
    n=np.bincount(g[inside&seed],minlength=g.max()+1)
    return dil((n[g]>=12)&inside,1)&mask,edge
def solve(k):
    z=np.load(f'data/z{k}.npy')
    modes,labels=layers(z)
    seq=np.load(I/f'data/{k}.npy',mmap_mode='r')
    m=index[k]['frames'][0]
    ix=sorted(set([max(0,min(len(seq)-1,m+j)) for j in range(-45,46,4) if abs(j)>3]))
    a=seq[m]
    tracks=get_tracks(a,seq[ix])
    print(k,modes,flush=True)
    result=[];record=[]
    for group,d in reversed(list(enumerate(modes[1:],1))):
        layer=(labels==group)&(abs(z/d-1)<.18)
        support=erode(layer,3)
        fg=components(z<d*.77,300)
        if support.sum()<2000 or not fg.any():continue
        zone=dil(fg,8)&dil(support,64)
        zone[:12]=False;zone[-12:]=False;zone[:,:12]=False;zone[:,-12:]=False
        y,x=np.where(zone)
        if len(x)<50:continue
        candidates=[];log=[];pics=[]
        # Reject migrating foreground colors BEFORE temporal voting.
        # Compare against a bank of local measured background patches.
        sy,sx=np.where(support&dil(zone,24))
        def vector(col,u,v):
            lab=cv2.cvtColor(cv2.GaussianBlur(col,(3,3),.9),cv2.COLOR_RGB2LAB)
            return np.column_stack([u/50,v/60,lab[u,v]/[16,7,7]])
        if not len(sy):continue
        material=cKDTree(vector(a,sy,sx))

        for j,pair in zip(ix,tracks):
            ans=fit(a,seq[j],pair,support)
            if ans is None:continue
            col,near,stats=ans
            stats['frame']=int(j);log.append(stats)
            # New color must be reachable from a matching background region in the donor.
            err=abs(col.astype('i2')-a).mean(2)
            reachable,_=grow(col,near&dil(layer,68)&(col.max(2)>40),support&(err<13))
            valid=reachable&((err>22)|~fg)
            accepted=valid&zone&fg
            yy,xx=np.where(accepted)
            dist,_=material.query(vector(col,yy,xx),distance_upper_bound=1.1)
            valid[yy,xx]=np.isfinite(dist)
            if j>=76:pics.append(col)
            vals=col[y,x].astype('i2');vals[~valid[y,x]]=-1000
            candidates.append(vals)
        if len(candidates)<3:continue
        stack=np.stack(candidates)
        # Find strongest temporal mode at each position. At least three separated frames.
        best=np.zeros(len(x),int);chosen=np.zeros((len(x),3),'f')
        for item in stack:
            diff=abs(stack-item).max(2)
            yes=(diff<16)&(item[None,:,0]>=0)
            count=yes.sum(0)
            update=(count>best)&(count>=3)
            if update.any():
                chosen[update]=(stack[:,update]*yes[:,update,None]).sum(0)/count[update,None]
                best[update]=count[update]
        c=a.copy();c[y,x]=chosen.clip(0,255)
        hit=np.zeros_like(zone);hit[y,x]=best>=3
        # Independent material test on the consensus mosaic only.
        agreed=hit&fg
        c[~agreed]=a[~agreed]
        bg=layer&~fg
        # Bridge a narrow transition band by actual consensus, never by foreground pixels.
        bridge=hit&~fg&~layer
        c[bridge]=chosen[bridge[y,x]]
        reachable,edge=grow(c,(bg|agreed|bridge)&zone,bg&erode(layer,1))
        consistent=compatible(a,erode(bg,2)&dil(zone,20),c,agreed)
        # Suppress fine fragments and nearly matching colors inside the foreground.
        diff=abs(c.astype('i2')-a).mean(2)
        distinct=cv2.blur(diff.astype('f'),(9,9))>34
        real=components(agreed&consistent&distinct,48)
        # Require physical adjacency to the matched background, not islands
        # floating inside a face or a continuous garment.
        _,comp=cv2.connectedComponents(real.astype('uint8'))
        connected=np.bincount(comp[real&dil(bg,6)],minlength=comp.max()+1)
        real &= (connected[comp]>=8)
        real=components(dil(erode(real,2),2)&real,40)
        if pics:
            debug=[*pics[-3:],c,*[np.repeat((b*255).astype('uint8')[:,:,None],3,axis=2) for b in [agreed,consistent,reachable,real]]]
            cv2.imwrite(f'figures/debug{k}_{group}.png',np.hstack([b[60:400,320:470,::-1] for b in debug]))
        weight=cv2.GaussianBlur(real.astype('f'),(7,7),1.4)*real
        print('  ',group,len(log),int(agreed.sum()),int(real.sum()),flush=True)
        record.append(dict(depth=d,layer=group,fits=log,accepted=int(real.sum())))
        result.append((d,c,weight,edge))
    if not result:result=[(modes[-1],a,np.zeros_like(z),np.zeros_like(z,bool))]
    np.savez_compressed(f'data/{k}.npz',depth=[v[0] for v in result],color=[v[1] for v in result],wt=[v[2] for v in result],labels=labels)
    Path(f'data/{k}.json').write_text(json.dumps(record))
    pal=np.array([[242,166,90],[98,184,156],[96,136,198],[158,120,196],[216,90,90],[32,112,90]])
    depth=(a*.44+pal[labels%len(pal)]*.56).astype('uint8')
    mask=a.copy();overlay=a.copy()
    for d,c,w,edge in reversed(result):
        mask[w>.1]=[0,240,150];overlay[w>.1]=c[w>.1]
        depth[edge]=[22,24,28]
    strip([a,depth,mask,overlay],['原始帧','深度分组与颜色边界','通过筛选的背景位置','移开前景后的候选颜色']).resize((1160,402)).save(f'figures/{k}_layers.png')
if __name__=='__main__':
    for k in sys.argv[1:] or ids:solve(k)
